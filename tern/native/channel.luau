-- Tern 0.9.55 forces every block in a package with UI entries to use a model
-- instead of a view. Keep the existing dashboard renderer in Sterna. The two
-- window VMs share a UI thread, not a kv store. Each direction has one writer
-- per window, and the recipient consumes the batch before dispatching it.
local LIMIT = 2097152

local function readBatch(path, consume)
	if not tern.fs.exists(path) then return nil end
	local ok, batch = pcall(tern.fs.read, path, LIMIT)
	if ok then ok, batch = pcall(tern.json.decode, batch) end
	local valid = ok and type(batch) == "table" and (batch[1] ~= nil or not next(batch))
	if consume or not valid then tern.fs.remove(path) end
	if valid then return batch end
	tern.log.warn("sterna: discarding invalid UI queue", path)
	return nil, "Invalid or oversized native UI queue"
end

return function(native: boolean, receive, open)
	local dir = tern.plugin.data .. (if native then "" else "/../sterna-native")
	local inbox, outbox, lease
	local epoch, last, failure
	local listening = true
	local function start(cx)
		local base = dir .. "/" .. tern.sha256(cx:window_key())
		inbox = base .. (if native then ".models" else ".events")
		outbox = base .. (if native then ".events" else ".models")
		lease = base .. ".active"
		-- Never replay a previous VM's controls or answers.
		if tern.fs.exists(inbox) then tern.fs.remove(inbox) end
	end
	local function active()
		if not lease or not tern.fs.exists(lease) then return false end
		local ok, raw = pcall(tern.fs.read, lease, 64)
		if not ok then return false end
		local generation, stamp = string.match(raw, "^(%S+) (%S+)$")
		local at = tonumber(stamp)
		local now = os.clock()
		if not tonumber(generation) or not at or at > now or now - at >= 90 then return false end
		-- An unload and a new lease can both happen between adjacent polls.
		if not epoch or not next(open) then epoch = generation end
		return generation == epoch
	end
	local function resetNative()
		-- Replace even a pending mount. The native VM drains before acting on clicks.
		tern.fs.write(outbox, '[{"op":"reset"}]')
	end
	tern.on("unload", function()
		if not lease then return end
		if native then
			if tern.fs.exists(lease) then tern.fs.remove(lease) end
		elseif next(open) or failure then
			resetNative()
		end
	end)
	local function deliver(msg, cx)
		local ok, err = pcall(receive, msg, cx)
		if not ok then tern.log.error("sterna: native UI message", err) end
	end
	local function disconnect(reason, cx)
		if native then
			deliver({ op = "reset" }, cx)
			epoch, last = nil, nil
		else
			for id, spec in open do
				deliver({ id = id, token = spec.token, reason = "failed", error = reason }, cx)
			end
			epoch = nil
			resetNative()
		end
	end
	local function drain(cx)
		if not inbox then return end
		if not native and next(open) and not active() then failure = "Native UI disconnected or reloaded" end
		if failure then
			local reason = failure
			failure = nil
			disconnect(reason, cx)
			return
		end
		local batch, err = readBatch(inbox, true)
		if err then disconnect(err, cx) end
		if not batch then return end
		for _, msg in batch do
			if type(msg) == "table" then deliver(msg, cx) end
		end
	end
	local function poll(cx)
		if not inbox then start(cx) end
		drain(cx)
		if native and (not last or os.clock() - last >= 30) then
			local now = os.clock()
			epoch = epoch or tostring(now)
			tern.fs.write(lease, epoch .. " " .. tostring(now))
			last = now
		end
	end
	local function tick(cx)
		if not cx then tern.timer(80, tick); return end
		local ok, err = pcall(poll, cx)
		if not ok then tern.log.error("sterna: native UI poll", err) end
		local busy = next(open) ~= nil or failure ~= nil
		listening = native or busy
		if listening then tern.timer(if busy then 80 else 250, tick) end
	end
	local function publish(message)
		local batch = readBatch(outbox, false) or {}
		local prev = batch[#batch]
		-- An update queued before the mount is consumed is the initial model.
		if message.op == "update" and type(prev) == "table" and (prev.op == "mount" or prev.op == "update")
			and prev.id == message.id and prev.token == message.token then
			prev.model = message.model
		else
			table.insert(batch, message)
		end
		local raw = tern.json.encode(batch)
		if #raw > LIMIT then error("Native UI queue too large") end
		tern.fs.write(outbox, raw)
	end
	local function send(message)
		if not listening then
			listening = true
			tern.timer(80, tick)
		end
		-- A focus or click can be the last frame before Tern idles. Publish
		-- synchronously so the other focus handler can consume it in this frame.
		local ok, err = pcall(publish, message)
		if not ok then failure = tostring(err) end
	end
	tern.timer(0, tick)
	return send, active, drain
end
