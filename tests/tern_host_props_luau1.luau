do (function()
	local provenance = {
		["On you keeps full bounded replies and stable wait identities"] = "86face7",
		["foreign daemon rows cannot target local pane IDs or masquerade as closed"] = "30a9a7a",
		["job events respect daemon stamps even when no daemon id is available"] = "30a9a7a,3aa13de",
		["failed job completion deliveries retry until accepted without losing status"] = "30a9a7a",
		["failed scans back off and waiting ticks stay scheduled when publishing fails"] = "30a9a7a",
		["usage freshness is the oldest enabled provider's newest account reading"] = "30a9a7a",
		["failed usage fetches always give a usable reason"] = "30a9a7a",
		["preference navigation uses native icons without change-count badges"] = "f8ca228",
		["partial health, snoozable waits, and short weekly history stay truthful"] = "d1a4ddf,10eb3ce",
		["waiting change detection prefers the small stamp and falls back for older writers"] = "d1a4ddf",
		["Waiting key hints name the actual manual-wait control"] = "c4fd167",
		["widget countdowns are stable within each minute and advance on the minute tick"] = "0db0eba",
		["Launch, Restore all and Resume cooldowns ignore wall-clock rollback"] = "52e3942,155da9f",
	}
	local function regression(name, body)
		assert(provenance[name], "missing fix provenance: " .. name)
		check("luau1: " .. name .. " [" .. provenance[name] .. "]", body)
	end

	local function generated(name, body)
		regression(name, function()
			local oldOs, oldTimer = os, tern.timer
			fake.seeds(function(seed)
				local draw = fake.rng(seed * 7919)
				local clock = { mono = 10000 + draw(1, 5000), wall = 1796000040 + 60 * draw(1, 1000) }
				os = table.clone(oldOs)
				os.clock = function() return clock.mono end
				os.time = function(t) return if t then oldOs.time(t) else clock.wall end
				tern.timer = function() end
				fake.reset()
				fake.frozenKv = false
				store.daemonId, store.daemonKnown, store.waitingSkipped = "ours", true, nil
				store.waiting, store.waitingTicking, store.waitingAgain, store.waitingRecheck = nil, false, false, false
				store.paneStates, store.panesListed, store.waitingMemo = {}, false, nil
				store.jobEventAt, store.paneGoneAt, store.jobPending = {}, {}, {}
				store.scanning, store.scanRetryAt, store.waitingRaw = false, 0, ""
				store.summarySig, store.waitingSig, store.waitingActionsSig = "", "", nil
				store.waitingError, store.waitingHealth, store.waitingUncheckedSince = nil, nil, nil
				store.agents, store.usage, store.update = nil, nil, nil
				store.waitingAcking, store.waitingActions = {}, nil
				store.helperSeq += 1
				prefs.noteDetected({ detected = { { id = "claude", name = "Claude" }, { id = "codex", name = "Codex" } } }, store.helperSeq)
				store.fetching, store.fetchQueued = false, nil
				table.clear(blocks)
				body(draw, clock, oldOs)
			end, function()
				os, tern.timer = oldOs, oldTimer
			end)
		end)
	end

	local function block()
		local cx = { pane = 99, toasts = {} }
		cx.toast = function(_, ...) table.insert(cx.toasts, { ... }) end
		cx.render = function() end
		cx.open = function() end
		return { cx = cx, launched = {}, closed = false, tab = "waiting", filter = "", peek = false }
	end

	local function nodes(root, predicate)
		local out, seen = {}, {}
		local function walk(node)
			if type(node) ~= "table" or node == fake.any or seen[node] then return end
			seen[node] = true
			if predicate(node) then table.insert(out, node) end
			for _, v in node do walk(v) end
		end
		walk(root)
		return out
	end

	local function matching(script, arg)
		local out = {}
		for _, run in fake.runsOf(script) do if fake.has(run.argv, arg) then table.insert(out, run) end end
		return out
	end

	local function answer(run, result)
		local err = fake.answer(run, result)
		assert(err == nil, err)
	end

	generated("On you keeps full bounded replies and stable wait identities", function(draw)
		local rows = {}
		for _ = 1, draw(2, 10) do
			local id = "w" .. draw(1, 999999)
			local char = string.char(draw(65, 90))
			table.insert(rows, { id = id, label = id, text = "answer " .. id, report = char .. string.rep("q", draw(241, 550)), mark = "! " })
		end
		local b, r = block(), { session_id = "s", waits = {}, on_you = rows }
		local function rendered()
			local view = waitingPeek(b, r, 0)
			local keyed = {}
			for _, n in nodes(view, function(n) return n.p and type(n.p.key) == "string" and (n.p.key:sub(1, 7) == "report-" or n.p.key:sub(1, 7) == "on-you-") end) do keyed[n.p.key] = fake.text(n) end
			return fake.text(view), keyed
		end
		local text, before = rendered()
		for _, row in rows do
			local expected = if #row.report <= 400 then row.report else row.report:sub(1, 399) .. "…"
			assert(text:find(expected, 1, true), "reply clipped before 400 characters")
			assert(before["report-" .. row.id] and before["on-you-" .. row.id], "wait identity not retained by rendered nodes")
		end
		table.remove(rows, draw(1, #rows))
		local _, after = rendered()
		for _, row in rows do
			assert(before["report-" .. row.id] == after["report-" .. row.id] and before["on-you-" .. row.id] == after["on-you-" .. row.id], "closing a wait changed another wait's rendered identity")
		end
	end)

	generated("Waiting key hints name the actual manual-wait control", function(draw)
		local b = block()
		b.filter = if draw(0, 1) == 1 then "" else "filter-" .. draw(1, 100)
		local hints = fake.text(dockView(b, 0))
		local actions = fake.text(waitingPeek(b, { pane = draw(1, 500), waits = {} }, 0))
		assert(hints:find("f2", 1, true) and hints:find("manual\u{a0}wait", 1, true), "F2 mislabels its action")
		assert(actions:find("Manual wait…", 1, true), "named control missing")
	end)

	regression("preference navigation uses native icons without change-count badges", function()
		fake.reset()
		fake.kv.settings = { sidebarColors = false }
		local s = prefs.new(block().cx, "general")
		local function rendered()
			local views = nodes(prefs.layer(s), function(n) return n.ui == "node" and n.args[1] == "prefs" end)
			assert(#views == 1)
			return views[1].args[2]
		end
		local native = { chart = true, server = true, users = true, eye = true, sliders = true, globe = true }
		local seen = {}
		for _, page in rendered().pages do
			assert(not seen[page.id] and native[page.icon] and page.changed == nil, "invalid navigation item: " .. page.id)
			seen[page.id] = true
			prefs.event(s, { ev = "action", act = "page", value = page.id })
			local view = rendered()
			assert(view.page == page.id, "could not navigate to " .. page.id)
			for _, section in view.sections do
				assert(section.page == page.id, "navigation left another page's controls visible")
			end
			if page.id == "sidebar" then
				assert(#nodes(view.sections, function(n) return n.id == "sidebarColors" and n.changed end) == 1,
					"the modified setting itself should still be marked")
			end
		end
		assert(seen.sidebar, "no navigation to sidebar settings")
	end)

	generated("job events respect daemon stamps even when no daemon id is available", function(draw)
		local pane, own = draw(1, 500), "daemon-" .. draw(1, 1000)
		local mode = draw(1, 4)
		store.daemonId = if mode <= 2 then own else nil
		store.daemonKnown = mode ~= 3
		store.waitingSkipped = if draw(0, 1) == 1 then "another daemon" else nil
		local stamp = if draw(0, 1) == 1 then own else "foreign-" .. own
		local waitStamp = if draw(0, 1) == 1 then stamp else nil
		local rowStamp = if draw(0, 1) == 1 then stamp else nil
		local effective = waitStamp or rowStamp
		local expected = if effective ~= nil and (store.daemonId ~= nil or not store.daemonKnown) then effective == store.daemonId else store.waitingSkipped == nil
		local row = { pane = pane, daemon = rowStamp, waits = { { kind = "job", state = "waiting", daemon = waitStamp, condition = { pane = pane } } } }
		store.waiting = { panes = { row }, sessions = {}, counts = {}, health = {} }
		fake.panes = { { pane = pane } }
		fake.handlers.command_finished({ pane = pane, status = draw(0, 255) })
		local events = matching("sterna_waiting.py", "job_finished")
		assert(#events == (if expected then 1 else 0), "sent wrong daemon's event")
		if expected then
			local at = table.find(events[1].argv, "--daemon")
			assert((at ~= nil) == (store.daemonId ~= nil), "incorrect event scope")
			if at then assert(events[1].argv[at + 1] == own) end
		end
	end)

	generated("failed job completion deliveries retry until accepted without losing status", function(draw)
		local pane, status = draw(1, 500), draw(0, 255)
		store.waiting = { panes = { { pane = pane, daemon = "ours", waits = { { kind = "job", state = "waiting" } } } }, sessions = {} }
		fake.panes = { { pane = pane } }
		fake.handlers.command_finished({ pane = pane, status = status })
		for i = 1, draw(1, 7) do
			local events = matching("sterna_waiting.py", "job_finished")
			assert(#events == i)
			local argv = events[i].argv
			assert(argv[table.find(argv, "--status") + 1] == tostring(status), "retry changed exit status")
			assert(fake.has(argv, "ours"), "retry lost the daemon scope")
			reconcilePanes()
			assert(#matching("sterna_waiting.py", "job_finished") == i, "duplicated in-flight event")
			answer(events[i], { status = draw(1, 20) })
			reconcilePanes()
		end
		local events = matching("sterna_waiting.py", "job_finished")
		answer(events[#events], { stdout = fake.json({ ok = true }) })
		reconcilePanes()
		assert(#matching("sterna_waiting.py", "job_finished") == #events, "resent an accepted completion")
	end)

	generated("failed scans back off and waiting ticks stay scheduled when publishing fails", function(draw, clock)
		scanAgents()
		assert(not fake.has(fake.runsOf("sterna_agents.py")[1].argv, "--history-limit"), "sweep discarded history the dashboard has not requested yet")
		answer(fake.runsOf("sterna_agents.py")[1], { status = draw(1, 20) })
		scanAgents()
		assert(#fake.runsOf("sterna_agents.py") == 1, "failed sweep spawned again right away")
		clock.mono += draw(1, 59)
		scanAgents()
		assert(#fake.runsOf("sterna_agents.py") == 1, "failed sweep spawned again before a minute")
		clock.mono += 60
		scanAgents()
		assert(#fake.runsOf("sterna_agents.py") == 2, "backoff never expired")
		local delay = draw(1, 600)
		fake.failKv.waitingView = true
		waitingTick()
		answer(matching("sterna_waiting.py", "tick")[1], { stdout = fake.json({ view = { panes = {}, sessions = {}, health = {} }, actions = {}, next_tick_s = delay }) })
		assert(store.waitingAtMono == clock.mono + delay and store.waitingAt == clock.wall + delay, "failed publish lost the next tick")
	end)

	generated("usage freshness is the oldest enabled provider's newest account reading", function(draw, _, realOs)
		local base, expected, newest = 1796000000, math.huge, 0
		local records, disabled = {}, {}
		for _, id in { "claude", "codex" } do
			local on = draw(0, 1) == 1
			if not on then table.insert(disabled, id) end
			local providerNewest = 0
			for _ = 1, draw(0, 5) do
				local at = base + draw(1, 10000)
				table.insert(records, { id = id, cachedAt = realOs.date("!%Y-%m-%dT%H:%M:%SZ", at) })
				providerNewest, newest = math.max(providerNewest, at), math.max(newest, at)
			end
			if on then expected = math.min(expected, providerNewest) end
		end
		fake.kv.settings = { disabledProviders = disabled }
		assert(measuredAt({ providers = records }, true) == (if expected == math.huge then 0 else expected), "fresh provider concealed a stale enabled one")
		assert(measuredAt({ providers = records }) == newest)
	end)

	generated("partial health, snoozable waits, and short weekly history stay truthful", function(draw, clock, realOs)
		local partial = draw(0, 1) == 1
		local stale = draw(0, 1) == 1
		local checked = clock.wall - (if stale then draw(901, 5000) else draw(0, 899))
		store.waiting = { panes = {}, sessions = {}, counts = {}, health = {
			checked_at = realOs.date("!%Y-%m-%dT%H:%M:%SZ", checked), error = "problem-" .. draw(1, 100000),
			error_kind = if partial then "partial" else "failed", agents_stale_since = realOs.date("!%Y-%m-%dT%H:%M:%SZ", checked - 1000),
		} }
		publishSummary()
		local text = fake.text(fake.kv.summary.waiting.health)
		assert((text:find("Last check:", 1, true) ~= nil) == (partial and not stale), "partial check was described as unchecked")
		assert((text:find("Waits not checked since", 1, true) ~= nil) == (not partial or stale))
		if partial and not stale then assert(text:find("session scan stale since", 1, true)) end
		local waits, best, bestAt = {}, nil, math.huge
		for i = 1, draw(2, 12) do
			local at = clock.wall + draw(1, 100000)
			local w = { id = "w" .. i, kind = if i % 2 == 0 then "job" else "time", state = "waiting", ball = if draw(0, 1) == 1 then "on_me" else "on_machine", snoozable = draw(0, 1) == 1, due_at = realOs.date("!%Y-%m-%dT%H:%M:%SZ", at) }
			table.insert(waits, w)
			if w.snoozable and w.ball == "on_me" and at < bestAt then best, bestAt = w, at end
		end
		local due = firstDue({ waits = waits })
		assert(due == best, "Snooze ignored the CLI's eligibility or on-me boundary")
		local row = { session_id = "s" .. draw(1, 99999), live = draw(0, 1) == 1, waits = waits }
		local view = waitingPeek(block(), row, clock.wall)
		local snooze = nodes(view, function(n) return n.ui == "button" and n.args[2].key == "wait_snooze" end)
		assert(#snooze == (if best then 1 else 0), "Snooze control disagrees with generated wait eligibility")
		if best then assert(snooze[1].args[1] == "Snooze 1d", "day-long snooze is mislabeled as a due-date increment") end
		assert(not fake.text(view):find("+1 day", 1, true), "obsolete increment label remains visible")
		local minutes, pct = 10080, draw(1, 99)
		local duration = minutes * 60
		local full = draw(0, 1) == 1
		local start = clock.wall - (if full then duration + draw(1, 10000) else draw(10000, duration - 10000))
		local snap = { providers = { { id = "claude", ok = true, secondary = { windowMinutes = minutes, usedPercent = pct, runs = { { start, clock.wall, pct, clock.wall + duration } } } } } }
		local widget = usageWidgets(snap, clock.wall)["claude-7d"]
		assert(widget and widget.series and #widget.series >= 2)
		assert((widget.title:find("Graph since ", 1, true) ~= nil) == not full, "short weekly graph omitted its start")
	end)

	generated("waiting change detection prefers the small stamp and falls back for older writers", function(draw)
		local stamp, state = "stamp-" .. draw(1, 999999), "state-" .. draw(1, 999999)
		fake.files[WAITING_FILE] = state
		assert(readWaiting() == state, "old writer's state change not detected")
		fake.files[STATE_DIR .. "/waiting.stamp"] = stamp
		assert(readWaiting() == stamp, "stamp not used")
		fake.files[WAITING_FILE] = state .. "changed"
		assert(readWaiting() == stamp and readWaiting(WAITING_FILE) == state .. "changed", "explicit state read confused with cheap change signal")
	end)

	generated("widget countdowns are stable within each minute and advance on the minute tick", function(draw, clock, realOs)
		clock.wall = clock.wall // 60 * 60
		local reset = clock.wall + draw(200, 5000)
		store.usage = { providers = { { id = "claude", ok = true, primary = { usedPercent = draw(1, 99), windowMinutes = 300, resetsAt = realOs.date("!%Y-%m-%dT%H:%M:%SZ", reset) } } } }
		publishSummary()
		local before = tern.json.encode(fake.kv.summary.usage)
		clock.wall += draw(1, 59)
		publishSummary()
		assert(tern.json.encode(fake.kv.summary.usage) == before, "a rebuild rewrote the clock-dependent widgets within a minute")
		clock.wall = clock.wall // 60 * 60 + 120
		store.cacheReadAt, store.waitingAtMono, store.waitingAt = math.huge, math.huge, math.huge
		store.agentsRaw, store.waitingRaw, store.scanRetryAt = "", "", math.huge
		ticks = 119
		tick()
		assert(tern.json.encode(fake.kv.summary.usage) ~= before, "countdown froze without a data rebuild")
	end)

	generated("Launch, Restore all and Resume cooldowns ignore wall-clock rollback", function(draw, clock)
		local b, age = block(), draw(0, 120)
		local r = { host = "tern", provider = "omp", sessionId = "s" .. draw(1, 999999), resumeCommand = "omp --resume x", closedBy = "reboot" }
		store.agents = { agents = {}, history = { r } }
		b.launched[recordKey(r)] = clock.mono - age
		clock.wall -= draw(1, 1000000)
		launchRecord(b, r)
		assert(#matching("sterna_focus.py", "--launch") == (if age < 60 then 0 else 1), "Launch cooldown follows wall time")
		fake.runs, b.launched = {}, { [recordKey(r)] = clock.mono - age }
		restoreAll(b)
		assert(#matching("sterna_focus.py", "--launch-all") == (if age < 60 then 0 else 1), "Restore cooldown follows wall time")
		fake.runs = {}
		local waiting = { session_id = r.sessionId, live = false, waits = {} }
		b.launched = { [waitKey(waiting)] = clock.mono - age }
		waitingOpen(b, waiting)
		assert(#matching("sterna_waiting.py", "resume") == (if age < 60 then 0 else 1), "Resume cooldown follows wall time")
		local buttons = nodes(waitingPeek(b, waiting, clock.wall), function(n) return n.ui == "button" and n.args[1] == "Resume" end)
		assert(#buttons == 1 and buttons[1].p.busy == (age < 60 or b.busy ~= nil), "rendered cooldown disagrees with action")
		if age >= 60 then
			answer(matching("sterna_waiting.py", "resume")[1], { stdout = fake.json({ ok = true, command = r.resumeCommand, cwd = "/work" }) })
			assert(fake.kv.waitingRequest.session == r.sessionId and fake.kv.waitingRequest.cwd == "/work" and fake.kv.waitingRequest.command == r.resumeCommand, "Waiting Resume omitted the identity or folder its reservation needs")
			clock.mono += draw(60, 200)
			clock.wall -= draw(1, 1000000)
			waitingOpen(b, waiting)
			assert(#matching("sterna_waiting.py", "resume") == 2, "successful Resume stored a wall-clock cooldown")
		end
	end)

	generated("foreign daemon rows cannot target local pane IDs or masquerade as closed", function(draw)
		local pane = draw(1, 500)
		local foreign = { pane = pane, daemon = "foreign-" .. draw(1, 999999), live = true, session_id = "s" .. draw(1, 999999), ball = "on_me", status = "open" }
		local own = { pane = pane + 1, daemon = "ours", live = true, ball = "on_me", status = "open" }
		store.panesListed, store.paneStates = true, { [pane] = "closed", [pane + 1] = "running" }
		store.waiting = { panes = { foreign, own }, sessions = {}, counts = {}, health = {} }
		publishSummary()
		assert(fake.kv.summary.waiting.panes[tostring(pane)] == nil and fake.kv.summary.waiting.panes[tostring(pane + 1)] ~= nil, "foreign pane leaked into this daemon's summary")
		assert(cardPane(foreign, true) == nil and cardPane(own, true) == pane + 1, "card targeted a foreign pane number")
		local states = {}
		for _, group in waitingGroups("") do for _, row in group.rows do states[row] = group.states[row] end end
		assert(states[foreign] == "open" and states[own] == "running", "local pane state contaminated a foreign row")
		local b = block()
		fake.panes = { { pane = pane } }
		waitingOpen(b, foreign)
		assert(fake.kv.waitingRequest == nil and #fake.runsOf("sterna_focus.py") == 1, "foreign session opened a colliding local pane")
	end)

	generated("failed usage fetches always give a usable reason", function(draw)
		local status, timeout = draw(0, 100), draw(0, 1) == 1
		local stderr = if draw(0, 1) == 1 then "reason-" .. draw(1, 99999) else ""
		applyUsage({ status = status, timed_out = timeout, stderr = stderr, stdout = "not-json" })
		assert(type(store.usageError) == "string" and store.usageError ~= "", "failure displayed no reason")
		if not timeout then
			assert(store.usageError == (if stderr ~= "" then stderr elseif status ~= 0 then "exit " .. status else "unreadable answer"))
		end
	end)
end)() end
