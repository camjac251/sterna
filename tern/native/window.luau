-- Focus navigation is local to this window. Never wait for the other plugin's
-- timer to select a tab, and never carry the previous session's actions over.
local rail
local function localPane(cx, pane)
	if cx.hosts:current().kind == "remote" then return nil end
	for _, p in cx.session:panes() do
		if p.pane == pane then return p end
	end
	return nil
end

local function preview(pane, title)
	local m = { pane = pane, agents = rail.agents, preview = true, title = title or "Session",
		left = rail.left, width = rail.width, detailShare = rail.detailShare,
		transparent = rail.transparent, colors = rail.colors,
		status = "Reading session…", links = {}, actions = {}, waits = {} }
	for _, row in rail.agents do
		if row.pane == pane then
			m.title, m.project = row.title, row.project
			break
		end
	end
	tern.ui.update("rail", m)
end

local function railClick(cx, ev)
	if not rail then return false end
	if ev.ev == "jump" and rail.focusDirect then
		local pane = tonumber(ev.value)
		local p = localPane(cx, pane)
		if not p or p.parked then return false end
		for _, row in rail.agents do
			if row.pane == pane then
				cx.layout:focus(pane)
				return true
			end
		end
	end
	return false
end

local mounted = {}
local send, drain
local function unmount(id)
	mounted[id] = nil
	if id == "rail" then rail = nil end
	tern.ui.unmount(id)
end

local function apply(msg)
	local id, token = msg.id, msg.token
	if msg.op == "mount" then
		local age = os.clock() - token
		if age < 0 or age > 5 then error("Native UI mount expired; try again") end
		mounted[id] = token
		if id == "rail" then
			rail = msg.model
			rail.width = tern.kv.get("width")
			rail.detailShare = tern.kv.get("detailShare")
			rail.left = tern.kv.get("left") == true
		end
		tern.ui.mount(id, {
			ui = id, slot = msg.slot, model = msg.model,
			event = function(ev, nextCx)
				drain(nextCx)
				if mounted[id] ~= token then return end
				if id == "rail" and ev.ev == "dock" then
					rail.left = ev.value == "left"
					tern.kv.set("left", rail.left)
					return
				end
				if id == "rail" and ev.ev == "size" then
					rail[ev.key] = tonumber(ev.value)
					tern.kv.set(ev.key, rail[ev.key])
					return
				end
				if id == "rail" and railClick(nextCx, ev) then return end
				if id == "rail" and ev.ev == "hide" then unmount(id) end
				send({ id = id, token = token, event = { key = ev.key, ev = ev.ev, value = ev.value } })
			end,
			closed = function(reason, err)
				if mounted[id] == token then
					mounted[id] = nil
					if id == "rail" then rail = nil end
					send({ id = id, token = token, reason = reason, error = err })
				end
			end,
		})
	elseif token == mounted[id] then
		if msg.op == "update" then
			if id == "rail" then
				-- Tern can coalesce mount and update before the UI's first frame.
				msg.model.width, msg.model.detailShare = rail.width, rail.detailShare
				msg.model.left = rail.left
				rail = msg.model
			end
			tern.ui.update(id, msg.model)
		elseif msg.op == "close" then
			unmount(id)
		end
	end
end
local function receive(msg)
	if msg.op == "reset" then
		for id in mounted do unmount(id) end
		return
	end
	local id, token = msg.id, msg.token
	if (id ~= "rail" and id ~= "confirm") or type(token) ~= "number" then return end
	local ok, err = pcall(apply, msg)
	if not ok then
		if mounted[id] == token or msg.op == "mount" then unmount(id) end
		send({ id = id, token = token, reason = "failed", error = tostring(err) })
	end
end
local _
send, _, drain = require("./channel")(true, receive, mounted)
-- Internal action: deliver the first frame without waiting for the idle channel poll.
tern.command({
	id = "flush", title = "Sterna: Flush sidebar updates",
	available = function() return false end,
	run = drain,
})
tern.on("focus", function(ev, cx)
	if not rail then return end
	drain(cx)
	if not rail or not ev.pane or rail.pane == ev.pane then return end
	local p = localPane(cx, ev.pane)
	if p and not p.block then preview(p.pane, p.title) end
end)
