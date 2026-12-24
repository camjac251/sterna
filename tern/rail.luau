-- Only the service knows the URLs and command targets it will accept. A stop
-- keeps the version that was on screen when the confirmation opened.
local collapsed = {}
local model, pending
local left, width, share

local function element(ui, key, parent, class, tag)
	ui.el(key, parent, tag or "div")
	ui.classes(key, class)
end

local function text(ui, key, parent, value, class)
	if not value or value == "" then
		return
	end
	element(ui, key, parent, class or "rail-copy")
	ui.text(key, value)
end

local function button(ui, key, parent, label, class)
	element(ui, key, parent, class, "button")
	if label then
		ui.text(key, label)
	end
	ui.bind(key, "click")
end

local states = {
	working = { "●", "rail-working" },
	blocked = { "◆", "rail-blocked" },
	untracked = { "◌", "rail-info" },
	parked = { "Ⅱ", "rail-dim" },
}
local idle = { "○", "rail-dim" }

local function drawRow(ui, a, selected, old, wasSelected, first)
	local stateChanged = not old or a.state ~= old.state
	local titleChanged = not old or a.title ~= old.title
	local hintChanged = stateChanged or titleChanged or a.provider ~= old.provider
		or a.summary ~= old.summary or a.model ~= old.model or a.onMe ~= old.onMe
	local ageChanged = not old or a.age ~= old.age
	if not hintChanged and not ageChanged and selected == wasSelected then
		return
	end

	local key = "agent" .. a.pane
	local class = if selected then "rail-row rail-selected" else "rail-row"
	if not old then
		button(ui, key, "rows" .. first, nil, class)
		ui.el(key .. "-state", key, "div")
		element(ui, key .. "-title", key, "rail-grow rail-clip")
		element(ui, key .. "-attention", key, "rail-attention")
		element(ui, key .. "-age", key, "rail-dim")
	elseif selected ~= wasSelected then
		ui.classes(key, class)
	end
	if stateChanged then
		local state = states[a.state] or idle
		ui.text(key .. "-state", state[1])
		ui.classes(key .. "-state", "rail-glyph " .. state[2])
	end
	if titleChanged then
		ui.text(key .. "-title", a.title)
	end
	if not old or old.onMe ~= a.onMe then
		ui.classes(key .. "-attention", if a.onMe then "rail-attention rail-on-me" else "rail-attention")
		ui.text(key .. "-attention", if a.onMe then "On you" else "")
	end
	if ageChanged then
		ui.text(key .. "-age", a.age)
	end
	if hintChanged then
		local info = a.state .. (if a.onMe then " · On you" else "")
		if a.provider ~= "" then
			info ..= " · " .. a.provider
		end
		if a.model ~= "" then
			info ..= " · " .. a.model
		end
		local hint = a.title .. "\n" .. info
		if a.summary then hint ..= "\n\n" .. a.summary end
		ui.attr(key, "title", hint)
	end
end

local function showGroup(ui, first, project)
	local folded = collapsed[project]
	ui.text("arrow" .. first, if folded then "▸" else "▾")
	ui.classes("rows" .. first, if folded then "rail-hidden" else "rail-rows")
end

local function sameGroups(rows)
	if not model or #rows ~= #model.agents then
		return false
	end
	for i, a in rows do
		local old = model.agents[i]
		if old.pane ~= a.pane or old.project ~= a.project then
			return false
		end
	end
	return true
end

local function drawAgents(ui, m)
	local rows = m.agents
	if sameGroups(rows) then
		for i, a in rows do
			drawRow(ui, a, a.pane == m.pane, model.agents[i], a.pane == model.pane)
		end
		return
	end

	-- The scroll container survives even a reorder. Only rebuild its contents.
	if model then
		ui.remove("groups")
	end
	ui.text("count", tostring(#rows))
	ui.el("groups", "agents", "div")
	if #rows == 0 then
		text(ui, "empty", "groups", "No agents in this window", "rail-muted")
	end
	local first = 1
	while first <= #rows do
		local project = rows[first].project
		local last = first
		while last < #rows and rows[last + 1].project == project do
			last += 1
		end
		local key = "group" .. first
		button(ui, key, "groups", nil, "rail-project")
		ui.attr(key, "title", project)
		element(ui, "arrow" .. first, key, "rail-glyph")
		text(ui, key .. "-name", key, project, "rail-grow rail-clip")
		text(ui, key .. "-count", key, tostring(last - first + 1), "rail-dim")
		ui.el("rows" .. first, "groups", "div")
		showGroup(ui, first, project)
		for i = first, last do
			local a = rows[i]
			drawRow(ui, a, a.pane == m.pane, nil, nil, first)
		end
		first = last + 1
	end
end

-- The service versions actions, waits and links together. An age tick in a
-- different pane must not replace the button under the pointer.
local sessionFields = {
	"pane", "version", "project", "title", "branch", "facts", "health",
	"note", "recap", "earlier", "nextStep", "details", "refresh", "status",
}

local function sessionChanged(m)
	if not model then
		return true
	end
	for _, field in sessionFields do
		if model[field] ~= m[field] then
			return true
		end
	end
	return false
end

local function glyph(paths)
	return [[<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="16" height="16"
		fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">]]
		.. paths .. "</svg>"
end

local artwork = {
	rename = glyph([[<path d="M10 3 Q11 12 20 13 Q11 14 10 23 Q9 14 1 13 Q9 12 10 3Z M19 1v7 M15.5 4.5h7"/>]]),
	settings = glyph([[<path d="M2 5h4m5 0h11 M2 12h11m5 0h4 M2 19h4m5 0h11"/>
		<circle cx="8.5" cy="5" r="2.5"/><circle cx="15.5" cy="12" r="2.5"/><circle cx="8.5" cy="19" r="2.5"/>]]),
}

-- Session text, waits and links redraw apart, so a new recap cannot replace an
-- open Stop question.
local function drawWaits(ui, m)
	if model then
		ui.remove("waits")
	end
	element(ui, "waits", "waits-slot", "")
	if not m.pane or #m.waits == 0 then
		return
	end
	element(ui, "wait-heading", "waits", "rail-line rail-wait-heading")
	text(ui, "waiting", "wait-heading", "Waiting for", "rail-heading rail-grow")
	for _, action in m.actions do
		if action.id == "card_stop_all" then
			button(ui, action.id, "wait-heading", action.label, "rail-quiet rail-danger")
		end
	end
	for i, wait in m.waits do
		local row = "wait" .. i
		element(ui, row, "waits", "rail-line rail-wait")
		local label = if wait.pending then "Then: " .. wait.label elseif wait.overdue then "Overdue: " .. wait.label else wait.label
		text(ui, row .. "-label", row, label, if wait.overdue then "rail-warning rail-grow" else "rail-grow")
		if wait.id then
			local key, hint = "stop" .. i, "Stop waiting for " .. wait.label
			button(ui, key, row, "×", "rail-drop rail-danger")
			ui.attr(key, "title", hint)
			ui.attr(key, "aria-label", hint)
		end
	end
end

local function drawSession(ui, m)
	if model then
		if m.pane ~= model.pane then
			ui.scroll("detail", 0, 0)
		end
		ui.remove("head")
		ui.remove("session")
		ui.remove("linked")
	end
	element(ui, "head", "header", "rail-line")
	text(ui, "project", "head", m.project or "Session", "rail-heading rail-clip rail-grow")
	element(ui, "session", "session-slot", "")
	element(ui, "linked", "links-slot", "")
	local function icon(key, parent, label, symbol)
		button(ui, key, parent, symbol, if key == "hide" then "rail-icon rail-close" else "rail-icon")
		if artwork[key] then
			local art = key .. "-art"
			element(ui, art, key, "rail-art", "svg")
			ui.svg(art, artwork[key])
		end
		ui.attr(key, "title", label)
		ui.attr(key, "aria-label", label)
	end
	element(ui, "title-line", "session", "rail-title-line")
	text(ui, "title", "title-line", m.title, "rail-title")
	if m.renamePid then
		icon("rename", "title-line", "Regenerate session title")
	end
	if m.pane then
		element(ui, "actions", "session", "rail-actions")
		for _, action in m.actions do
			if action.id == "card_seen" then
				button(ui, action.id, "head", action.label, "rail-quiet rail-seen")
				ui.attr(action.id, "title", "Mark what is on you as seen")
			elseif action.id ~= "card_stop_all" then
				button(ui, action.id, "actions", action.label, "rail-quiet")
			end
		end
		button(ui, "aside", "actions", "Set aside…", "rail-quiet")
		if m.details then
			button(ui, "details", "actions", "Session card", "rail-quiet")
		end
	end
	icon("settings", "head", "Sidebar settings")
	icon("dock", "head", if left then "Move sidebar right" else "Move sidebar left", if left then "→" else "←")
	icon("hide", "head", "Hide sidebar (Ctrl+Alt+E)", "×")
	if m.status then
		text(ui, "status", "head", m.status, "rail-status rail-clip")
		ui.attr("status", "title", m.status)
	end
	if m.pane then
		if m.branch then
			text(ui, "branch", "session", m.branch, "rail-branch rail-clip")
			ui.attr("branch", "title", m.branch)
		end
		text(ui, "facts", "session", m.facts, "rail-muted")
		text(ui, "health", "session", m.health, "rail-warning")
		text(ui, "note", "session", m.note)
		text(ui, "recap", "session", m.recap, if m.earlier then "rail-muted" else nil)
		text(ui, "next", "session", m.nextStep, "rail-next")
		if #m.links > 0 then
			element(ui, "links-heading", "linked", "rail-line")
			text(ui, "links", "links-heading", "Links", "rail-heading rail-grow")
			if m.refresh then
				button(ui, "refresh", "links-heading", "Refresh GitHub", "rail-quiet")
			end
		end
		for i, link in m.links do
			button(ui, "link" .. i, "linked", link.label, "rail-link rail-clip")
			ui.attr("link" .. i, "title", link.url)
		end
	end
end

-- A native modal inside a sidebar sheet can trap input below the viewport, so
-- the question takes the place of the row it is about.
local function cancelStop(ui)
	if not pending then return end
	pending = nil
	drawWaits(ui, model)
end

-- The buttons name waits by position, so a reorder counts as a change too.
local function sameWaits(m)
	if model.pane ~= m.pane or model.stopSet ~= m.stopSet or #model.waits ~= #m.waits then
		return false
	end
	for i, wait in m.waits do
		if model.waits[i].id ~= wait.id then
			return false
		end
	end
	return true
end

local function render(ui, m)
	if not model or model.transparent ~= m.transparent or model.colors ~= m.colors then
		ui.attr("rail", "data-surface", if m.transparent == false then "tinted" else "clear")
		ui.attr("rail", "data-status", if m.colors == false then "plain" else "color")
	end
	local dropped = pending ~= nil and not sameWaits(m)
	if dropped then pending = nil end
	local changed = sessionChanged(m)
	if changed then
		drawSession(ui, m)
	else
		for _, action in m.actions or {} do
			if action.id == "card_seen" then ui.text(action.id, action.label) end
		end
	end
	if pending then
		pending.version = m.version
	elseif changed or dropped then
		drawWaits(ui, m)
	end
	drawAgents(ui, m)
	model = m
end

-- The outer split spans 560px plus its divider. The empty pane is transparent
-- to input. Snap only on release so terminal reflow doesn't interrupt a drag.
local function setWidth(ui, width)
	local step = math.clamp(math.round((width - 228) / 16), 0, 17)
	local pixels = 228 + step * 16
	ui.classes("space", "sv-pane sterna-width-" .. step)
	local basis = math.round(pixels / 560 * 10000)
	if left then
		ui.split("frame", "slot", "edge", "space", basis, false)
	else
		ui.split("frame", "space", "edge", "slot", 10000 - basis, false)
	end
	return pixels
end

local function setHeight(ui, fraction)
	local basis = math.clamp(math.round(fraction * 10000), 1200, 8800)
	ui.split("rail", "top", "separator", "bottom", basis, true)
	return basis / 10000
end

local function mount(ui, m)
	local saved = m.layout or {}
	if left == nil then left = saved.left == true end
	element(ui, "frame", "", if left then "sterna-frame sterna-left" else "sterna-frame sterna-right")
	ui.layer("frame", "sheet", { trap = "none" })
	if left then element(ui, "slot", "frame", "rail-slot") else element(ui, "space", "frame", "") end
	element(ui, "edge", "frame", "rail-edge")
	ui.attr("edge", "title", "Drag to resize the sidebar")
	if left then element(ui, "space", "frame", "") else element(ui, "slot", "frame", "rail-slot") end
	element(ui, "rail", "slot", "sterna-rail")
	element(ui, "top", "rail", "rail-top")
	element(ui, "header", "top", "rail-header")
	element(ui, "detail", "top", "rail-detail")
	element(ui, "content", "detail", "rail-session")
	for _, slot in { "session-slot", "waits-slot", "links-slot" } do
		element(ui, slot, "content", "")
	end
	element(ui, "separator", "rail", "rail-separator")
	ui.attr("separator", "title", "Drag to resize session details")
	element(ui, "bottom", "rail", "rail-bottom")
	element(ui, "agents-head", "bottom", "rail-line rail-agents-head")
	text(ui, "heading", "agents-head", "Agents", "rail-heading")
	element(ui, "count", "agents-head", "rail-dim")
	element(ui, "agents", "bottom", "rail-agents")
	element(ui, "footer", "bottom", "rail-footer")
	for _, label in { "Usage", "Agents", "Waiting", "History" } do
		button(ui, "tab-" .. string.lower(label), "footer", label, "rail-tab")
	end
	width = setWidth(ui, width or saved.width or 292)
	share = setHeight(ui, share or saved.detailShare or 0.32)
	render(ui, m)
end

local function event(ui, ev)
	if ev.ev == "resize" then
		local fraction = tonumber(ev.value)
		if ev.key == "frame" then
			width = setWidth(ui, (if left then fraction else 1 - fraction) * 560)
			ui.send("width", "size", tostring(width))
		elseif ev.key == "rail" then
			share = setHeight(ui, fraction)
			ui.send("detailShare", "size", tostring(share))
		end
		return
	end
	if ev.ev ~= "click" then
		return
	end
	local key = ev.key
	local answer = pending
	cancelStop(ui)
	if key == "dock" then
		-- A native split can only swap its pane order on a fresh mount.
		local current = model
		model = nil
		ui.remove("frame")
		left = not left
		mount(ui, current)
		ui.send("dock", "dock", if left then "left" else "right")
		return
	end
	if key == "settings" then
		ui.send(key, "settings", "sidebar")
		return
	end
	local tab = string.match(key, "^tab%-(%a+)$")
	if tab then
		ui.send(key, "dashboard", tab)
		return
	end
	if key == "confirm-stop" then
		if answer then ui.send(answer.id, "stop", answer.version) end
		return
	end
	local pane = string.match(key, "^agent(%d+)$")
	local first = string.match(key, "^group(%d+)$")
	local index = string.match(key, "^stop(%d+)$")
	local link = string.match(key, "^link(%d+)$")
	if pane then
		ui.send("agents", "jump", pane)
	elseif first then
		local project = model.agents[tonumber(first)].project
		collapsed[project] = if collapsed[project] then nil else true
		showGroup(ui, first, project)
	elseif key == "card_stop_all" or index then
		local wait = if index then model.waits[tonumber(index)] else nil
		pending = { id = if wait then wait.id else key, version = model.version }
		local row = if wait then "wait" .. index else "wait-heading"
		ui.classes(row, "rail-line rail-confirming")
		element(ui, "question", row, "rail-line rail-question")
		local prompt = if wait then "Stop waiting?" else "Stop all " .. #model.waits .. " waits?"
		text(ui, "prompt", "question", prompt, "rail-heading rail-grow")
		if wait then ui.attr("prompt", "title", wait.label) end
		-- Keep lands where the × was, so a double click cannot confirm.
		button(ui, "confirm-stop", "question", if wait then "Stop" else "Stop all", "rail-quiet rail-stop")
		button(ui, "cancel-stop", "question", "Keep", "rail-quiet")
		-- No Escape: Tern keeps the keyboard in the terminal, where it can interrupt the agent.
	elseif link then
		ui.send(link, "link", model.version)
	elseif string.match(key, "^card_") then
		if key == "card_seen" then ui.text(key, "Marking…") end
		ui.send(key, "action", model.version)
	elseif key == "hide" or key == "aside" or key == "rename" or key == "refresh" or key == "details" then
		ui.send(key, key, model.version or "")
	end
end

return { mount = mount, update = render, event = event }
