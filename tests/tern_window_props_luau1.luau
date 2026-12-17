do (function()
	local provenance = {
		["Stop requires a separate confirmation and acts once on the selected session"] = "735849b",
		["user-opened cards focus and prefer the pane extension over a stale scan"] = "68d37c1,eda5255",
		["manual Resume coalesces clicks throughout reservation and retries"] = "59c71d7,ab89d71,575425b",
		["blocked automatic resumes wait, retry, and expire including reboot stamps"] = "59c71d7,ab89d71,575425b",
		["remote windows leave local actions alone and toast delivery survives leader changes"] = "30a9a7a",
		["parked sole-tab sessions open without a false failure toast"] = "31b5ab0",
		["Tomorrow snoozes the next local date across calendar boundaries"] = "2d823cf",
		["protected interpreter prefixes reach the helper unchanged"] = "83c8ae6",
		["unused reservations return tokens, started tabs retain them"] = "d1a4ddf,c64d1d8,155da9f",
		["cancelled automatic resumes never open and release their reservation"] = "d1a4ddf,0b4c57f",
		["pane-close events and set-aside requests carry this daemon's scope"] = "d1a4ddf",
		["lost reservation answers wait only for the reservation lifetime"] = "9f5bd75",
		["an in-flight reservation survives a plugin reload without a duplicate writer"] = "9f5bd75",
		["only leaders remove outcomes absent from the outbox"] = "fe78a9b",
		["launch holds expire by elapsed time, not wall time"] = "ade030a",
		["session-card snooze labels describe the generated eligible waits"] = "10eb3ce",
	}
	local function generated(name, body)
		assert(provenance[name], "missing fix provenance: " .. name)
		check("luau1: " .. name .. " [" .. provenance[name] .. "]", function()
			for seed = 1, 40 do
				local value = seed * 7919
				local function draw(lo, hi)
					value = (value * 48271) % 2147483647
					return lo + value % (hi - lo + 1)
				end
				local oldOs, oldTimer, oldGet = os, tern.timer, tern.kv.get
				local clock = { mono = 10000 + draw(1, 5000), wall = 1796000000 + draw(1, 5000) }
				os = table.clone(oldOs)
				os.clock = function() return clock.mono end
				os.time = function(t) return if t then oldOs.time(t) else clock.wall end
				local timers = {}
				tern.timer = function(delay, cb) table.insert(timers, { delay = delay, cb = cb }) end
				fake.reset()
				fake.frozenKv = true
				table.clear(acted)
				table.clear(heldSince)
				table.clear(cardLive)
				table.clear(launchingSessions)
				opened, lastWaitingRequest = nil, nil
				table.clear(restoreWaiters)
				local ok, err = pcall(body, draw, clock, timers, oldOs)
				os, tern.timer, tern.kv.get = oldOs, oldTimer, oldGet
				assert(ok, "seed=" .. seed .. ": " .. tostring(err))
			end
		end)
	end

	local function context(pane)
		local cx = { panes = { { pane = pane, tab = 1 } }, focused = pane, canvases = {}, openedCards = {}, changes = {}, tabsOpened = {}, toasts = {}, closed = {}, nextPane = pane + 100 }
		cx.window_key = function() return "generated" end
		cx.session = {
			panes = function() return cx.panes end,
			tabs = function() return { { id = 1 } } end,
			sessions = function() return {} end,
			focused = function() return cx.focused end,
		}
		cx.hosts = { current = function() return { kind = "local" } end }
		cx.toast = function(_, level, text, sub) table.insert(cx.toasts, { level = level, text = text, sub = sub }) end
		cx.layout = {
			focus = function(_, id) cx.focused = id return true end,
			close = function(_, id)
				table.insert(cx.closed, id)
				for i = #cx.canvases, 1, -1 do if cx.canvases[i].pane == id then table.remove(cx.canvases, i) end end
				return true
			end,
			float = function(_, _, _, _, opts) cx.floatFocus = opts.focus return true end,
			new_tab = function(_, opts, reveal)
				table.insert(cx.tabsOpened, { opts = opts, reveal = reveal })
				return if cx.failTab then nil else cx.nextPane
			end,
			unpark = function(_, id)
				for _, p in cx.panes do if p.pane == id then p.parked = false end end
				return true
			end,
			move_to_new_tab = function() return nil, "already the only block of a tab" end,
			park = function() return true end,
			color_tab = function() end,
		}
		cx.canvas = {
			list = function() return cx.canvases end,
			open = function(_, opts)
				table.insert(cx.openedCards, opts)
				local id = cx.nextPane
				table.insert(cx.canvases, { pane = id, owner = "sterna", about = opts.about })
				return id
			end,
			set = function(_, _, opts) table.insert(cx.changes, opts) end,
		}
		return cx
	end

	local function answer(run, result, cx)
		run.cx = cx
		local err = fake.answer(run, result)
		assert(err == nil, err)
	end

	local function action(draw)
		local id = "r" .. draw(1, 999999)
		return { id = id, type = "resume", session = "session-" .. id, cwd = "/work/" .. id, command = "omp --resume " .. id }
	end

	local function matching(script, arg)
		local found = {}
		for _, run in fake.runsOf(script) do if fake.has(run.argv, arg) then table.insert(found, run) end end
		return found
	end

	local function request(cx, op, extra, seq)
		local r = { pane = cx.panes[1].pane, target = cx.panes[1].pane, op = op, seq = seq }
		for k, v in extra do r[k] = v end
		fake.kv.waitingRequest = r
		waitingRequest(cx)
	end

	generated("launch holds expire by elapsed time, not wall time", function(draw, clock)
		local cx = context(draw(1, 500))
		local command = "omp --resume s" .. draw(1, 999999)
		local age = draw(-200, 200)
		fake.kv.waitingLaunches = { [command] = clock.mono - age }
		clock.wall -= draw(1, 1000000)
		local pane, held = launchTab(cx, command, "/work")
		local expected = age >= 0 and age < 60
		assert(held == expected and #cx.tabsOpened == (if expected then 0 else 1), "wrong hold at age=" .. age)
		if not expected then
			assert(pane ~= nil)
			clock.mono += draw(60, 200)
			clock.wall -= draw(1, 1000000)
			launchTab(cx, command, "/work")
			assert(#cx.tabsOpened == 2, "wall rollback stretched the hold")
		end
	end)

	generated("protected interpreter prefixes reach the helper unchanged", function(draw)
		local prefix = { "/python/" .. draw(1, 1000), "-I", "-u" }
		fake.kv.python = prefix
		local get = tern.kv.get
		tern.kv.get = function(key)
			return if key == "python" then setmetatable(table.clone(prefix), { __metatable = "protected" }) else get(key)
		end
		local session = "s" .. draw(1, 99999)
		reserveSession(session, "/work", function() end)
		local argv = fake.runsOf("sterna_focus.py")[1].argv
		for i, token in prefix do assert(argv[i] == token, "lost interpreter token") end
		assert(fake.has(argv, session) and fake.has(argv, "--reserve"))
		assert(#fake.kv.python == #prefix, "helper arguments leaked into the saved prefix")
	end)

	generated("cancelled automatic resumes never open and release their reservation", function(draw)
		local a, cx = action(draw), context(draw(1, 500))
		fake.kv.waitingActions = { a }
		runActions(cx, true)
		local reserve = matching("sterna_focus.py", "--reserve")[1]
		assert(reserve)
		fake.kv.waitingActions = { { id = "other-" .. a.id, type = "toast" } }
		local token = "token-" .. draw(1, 999999)
		answer(reserve, { stdout = "reserved\n" .. token .. "\n" }, cx)
		assert(#cx.tabsOpened == 0, "opened an action withdrawn during reservation")
		local releases = matching("sterna_focus.py", "--release")
		assert(#releases == 1 and fake.has(releases[1].argv, token) and fake.has(releases[1].argv, a.session), "reservation not returned")
		assert(#matching("sterna_waiting.py", "ack") == 0, "acknowledged cancelled action")
	end)

	generated("unused reservations return tokens, started tabs retain them", function(draw)
		local a, cx = action(draw), context(draw(1, 500))
		local mode = draw(1, 5)
		cx.failTab = mode == 1
		if mode == 2 then a.command = "" end
		local manual = mode ~= 2 and draw(0, 1) == 1
		if manual then
			request(cx, "launch", { session = a.session, cwd = a.cwd, command = a.command }, 1)
		else
			fake.kv.waitingActions = { a }
			runActions(cx, true)
		end
		local reserves = matching("sterna_focus.py", "--reserve")
		assert(#reserves == 1 and #cx.tabsOpened == 0 and #matching("sterna_waiting.py", "ack") == 0, "resume opened or acknowledged before startup ownership")
		local at = table.find(reserves[1].argv, "--reserve")
		assert(reserves[1].argv[at + 1] == "omp" and reserves[1].argv[at + 2] == a.session and reserves[1].argv[at + 3] == a.cwd, "reservation lost the resumed session or command folder")
		local token = "token-" .. draw(1, 999999)
		answer(reserves[1], { status = if mode == 5 then 5 else 0, stdout = token .. "\n" }, if mode == 3 then nil else cx)
		local releases = matching("sterna_focus.py", "--release")
		assert(#releases == (if mode <= 3 then 1 else 0), "wrong reservation ownership after mode=" .. mode)
		if mode <= 3 then assert(fake.has(releases[1].argv, token)) end
		assert(#cx.tabsOpened == (if mode == 1 or mode == 4 then 1 else 0), "refused reservation started a writer")
		if mode == 4 then assert(cx.tabsOpened[1].opts.cwd == a.cwd, "tab opened outside the reserved folder") end
		if not manual then
			local expected = if mode >= 4 then "done" else "failed"
			assert(fake.kv.waitingResumes[a.id].result == expected)
			if mode == 5 then
				runActions(cx, true)
				local acks = matching("sterna_waiting.py", "ack")
				assert(#acks == 1 and fake.has(acks[1].argv, "done"), "another owner's resume was not acknowledged without starting a writer")
			end
		elseif mode == 5 then
			assert(cx.toasts[#cx.toasts].level == "info" and #matching("sterna_waiting.py", "ack") == 0, "manual already-owned session reported success or failure")
		end
	end)

	generated("blocked automatic resumes wait, retry, and expire including reboot stamps", function(draw, clock)
		local a, cx = action(draw), context(draw(1, 500))
		fake.kv.waitingActions = { a }
		local future = draw(0, 1) == 1
		local age = draw(0, 180)
		fake.kv.waitingResumes = { [a.id] = { blocked = if future then clock.mono + draw(1, 5000) else clock.mono - age, retryAt = clock.mono - draw(1, 20) } }
		runActions(cx, true)
		local runs = matching("sterna_focus.py", "--reserve")
		assert(#runs == 1, "due reservation not retried")
		local why = "unnamed writer-" .. draw(1, 999999)
		answer(runs[1], { status = 11, stderr = "sterna_focus: " .. why .. "\nhelper diagnostic" }, cx)
		local retry = future or age < 120
		assert(#cx.tabsOpened == 0 and #matching("sterna_waiting.py", "ack") == 0)
		if retry then
			local entry = fake.kv.waitingResumes[a.id]
			assert(entry.result == nil, "a temporary block failed immediately")
			clock.mono += draw(1, 14)
			runActions(cx, true)
			assert(#matching("sterna_focus.py", "--reserve") == 1, "retried before 15 seconds")
			clock.mono = entry.retryAt
			runActions(cx, true)
			assert(#matching("sterna_focus.py", "--reserve") == 2, "did not retry when due")
		else
			assert(fake.kv.waitingResumes[a.id].result == "failed" and fake.kv.waitingResumes[a.id].error == why, "expired uncertain owner lost its actionable reason")
			runActions(cx, true)
			local acks = matching("sterna_waiting.py", "ack")
			assert(#acks == 1 and fake.has(acks[1].argv, "failed") and fake.has(acks[1].argv, "--error=" .. why), "expired block lost its failure or leaked the helper prefix")
		end
	end)

	generated("manual Resume coalesces clicks throughout reservation and retries", function(draw, clock, timers)
		local cx, a = context(draw(1, 500)), action(draw)
		local extra = { session = a.session, cwd = a.cwd, command = a.command }
		request(cx, "launch", extra, 1)
		request(cx, "launch", extra, 2)
		assert(#matching("sterna_focus.py", "--reserve") == 1, "second click duplicated the pending reservation")
		local refusals = draw(1, 6)
		for i = 1, refusals do
			local reserves = matching("sterna_focus.py", "--reserve")
			answer(reserves[#reserves], { status = 11, stderr = "unnamed writer" }, cx)
			assert(#cx.tabsOpened == 0)
			local timer = timers[#timers]
			assert(timer.delay == 15000)
			clock.mono += 15
			timer.cb()
			request(cx, "launch", extra, i + 2)
			assert(#matching("sterna_focus.py", "--reserve") == i + 1, "duplicate retry loop")
		end
		local reserves = matching("sterna_focus.py", "--reserve")
		if draw(0, 1) == 1 then
			answer(reserves[#reserves], { stdout = "owned-token\n" }, cx)
			assert(#cx.tabsOpened == 1, "unblocked manual Resume did not open exactly once")
		else
			clock.mono += 120
			local why = "unnamed writer still active-" .. draw(1, 999999)
			answer(reserves[#reserves], { status = 11, stderr = "sterna_focus: " .. why .. "\nhelper diagnostic" }, cx)
			assert(#cx.tabsOpened == 0 and cx.toasts[#cx.toasts].level == "error" and cx.toasts[#cx.toasts].sub == why, "manual retry lost the failure reason or leaked its helper prefix")
			assert(#matching("sterna_waiting.py", "ack") == 0, "manual blocked resume acknowledged success")
			request(cx, "launch", extra, 1000)
			assert(#matching("sterna_focus.py", "--reserve") == #reserves + 1, "expired retry prevented a new user request")
		end
	end)

	generated("lost reservation answers wait only for the reservation lifetime", function(draw, clock)
		local a, cx = action(draw), context(draw(1, 500))
		local age = draw(-100, 200)
		fake.kv.waitingActions = { a }
		fake.kv.waitingResumes = { [a.id] = { since = clock.mono - age } }
		runActions(cx, true)
		assert(#matching("sterna_focus.py", "--reserve") == (if age >= 0 and age < 95 then 0 else 1), "wrong recovery at age=" .. age)
		assert(#cx.tabsOpened == 0 and #matching("sterna_waiting.py", "ack") == 0, "a lost answer pretended to launch")
	end)


	generated("an in-flight reservation survives a plugin reload without a duplicate writer", function(draw, clock)
		local a, cx = action(draw), context(draw(1, 500))
		fake.kv.waitingActions = { a }
		runActions(cx, true)
		assert(fake.kv.waitingResumes[a.id].since == clock.mono, "pending helper was not durably marked")
		table.clear(acted)
		clock.mono += draw(0, 94)
		runActions(cx, true)
		assert(#matching("sterna_focus.py", "--reserve") == 1 and #matching("sterna_waiting.py", "ack") == 0, "reload mistook an unanswered reservation for a completed launch")
		clock.mono += 96
		runActions(cx, true)
		assert(#matching("sterna_focus.py", "--reserve") == 2, "lost helper answer prevented recovery")
	end)
	generated("only leaders remove outcomes absent from the outbox", function(draw)
		local cx, entries = context(draw(1, 500)), {}
		for i = 1, draw(1, 12) do entries["r" .. i] = { result = if i % 2 == 0 then "done" else "failed", error = "reason-" .. i } end
		fake.kv.waitingActions, fake.kv.waitingResumes = {}, entries
		local before = tern.json.encode(entries)
		runActions(cx, false)
		assert(tern.json.encode(fake.kv.waitingResumes) == before, "follower lost durable outcomes")
		runActions(cx, true)
		assert(fake.kv.waitingResumes == nil, "leader never pruned completed outbox entries")
	end)

	generated("user-opened cards focus and prefer the pane extension over a stale scan", function(draw)
		local pane = draw(1, 500)
		local cx = context(pane)
		local current, stale, linked = "current-" .. draw(1, 99999), "old-" .. draw(1, 99999), "link-" .. draw(1, 99999)
		fake.kv.paneSessions = { [tostring(pane)] = { provider = "omp", session = stale } }
		fake.kv.waitingView = { sessions = { { pane = pane, live = true, session_id = stale } }, extension_panes = { [tostring(pane)] = { session = current } } }
		local explicit = draw(0, 1) == 1
		toggleCardOn(cx, pane, if explicit then linked else nil)
		local target = if explicit then linked else current
		assert(#cx.openedCards == 1 and cx.openedCards[1].focus and cx.floatFocus and cx.focused == cx.nextPane, "card buttons would receive no focus")
		local reads = matching("sterna_waiting.py", "card")
		assert(#reads > 0, "card never requested its session")
		for _, run in reads do assert(fake.has(run.argv, target) and not fake.has(run.argv, stale), "card read the stale session") end
		toggleCardOn(cx, pane)
		assert(#cx.closed == 1 and #cx.openedCards == 1, "focused card did not toggle closed")
		cx.focused = pane
		openCard(cx, pane, current)
		assert(cx.openedCards[2].focus == false and cx.focused == pane, "automatic card stole focus")
		toggleCardOn(cx, pane)
		assert(cx.focused == cx.nextPane and #cx.closed == 1, "glance toggle closed instead of focusing")
		toggleCardOn(cx, pane)
		request(cx, "open", { card = true }, draw(1, 99999))
		assert(#cx.openedCards == 3 and cx.openedCards[3].focus and cx.focused == cx.nextPane, "dashboard Card request opened a click-through glance")
	end)

	generated("Stop requires a separate confirmation and acts once on the selected session", function(draw)
		local pane = draw(1, 500)
		local cx = context(pane)
		local session = "s" .. draw(1, 99999)
		local about = CARD_ABOUT .. pane .. " for session " .. session .. ". Seen…"
		cx.canvases = { { pane = cx.nextPane, owner = "sterna", about = about } }
		fake.kv.summary = { waiting = { panes = { [tostring(pane)] = { session = session } } } }
		local record = { session_id = session, pane = pane, live = true, waits = { { id = "w1" }, { id = "w2" } } }
		fake.kv.waitingView = { sessions = { record } }
		refreshCards(cx)
		local function press() fake.handlers.canvas_action({ pane = cx.nextPane, owner = "sterna", act = "card_stop_all", about = about }, cx) end
		for _ = 1, draw(2, 6) do press() end
		assert(#matching("sterna_waiting.py", "stop") == 0 and #cx.closed == 0, "stopped under the unarmed label")
		local confirm = fake.mounts.confirm.event
		fake.kv.summary.waiting.health = { text = "Last check: one minute ago" }
		for _ = 1, draw(2, 5) do confirm({ key = "stop", ev = "answer", value = "confirm" }, cx) end
		local reads = matching("sterna_waiting.py", "list")
		assert(#reads == 1, "replayed confirmation checked more than once")
		record.waits = { { id = "w2" }, { id = "w1" } }
		answer(reads[1], { stdout = fake.json({ ok = true, sessions = { record } }) }, cx)
		local stops = matching("sterna_waiting.py", "stop")
		answer(stops[1], { stdout = fake.json({ ok = true }) }, cx)
		assert(#stops == 1 and fake.has(stops[1].argv, session) and fake.has(stops[1].argv, "--all") and #cx.closed == 1, "confirmation did not stop that session exactly once")
	end)

	generated("parked sole-tab sessions open without a false failure toast", function(draw)
		local pane = draw(1, 500)
		local cx = context(pane)
		cx.panes[1].parked = true
		request(cx, "open", {}, draw(1, 99999))
		assert(cx.focused == pane and not cx.panes[1].parked, "pane not opened")
		assert(#cx.toasts == 0, "successful sole-tab unpark reported failure")
	end)

	generated("Tomorrow snoozes the next local date across calendar boundaries", function(draw, clock, _, realOs)
		local year, month = draw(1971, 2030), draw(1, 12)
		local lengths = { 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31 }
		local febLast = realOs.date("!*t", realOs.time({ year = year, month = 3, day = 1, hour = 12 }) - 86400).day
		lengths[2] = febLast
		local day = if draw(0, 1) == 1 then lengths[month] else draw(1, lengths[month])
		local date = { year = year, month = month, day = day, hour = 23, min = 30, sec = 0 }
		local tomorrow = realOs.date("!%Y-%m-%d", realOs.time({ year = year, month = month, day = day, hour = 12 }) + 86400)
		os.date = function(format, at)
			if format == "*t" and at == nil then return date end
			-- A short DST day: adding 24h to late evening would already be two dates on.
			if at ~= nil then return realOs.date(format, at + 3600) end
			return realOs.date(format, clock.wall)
		end
		clock.wall = realOs.time(date)
		local cx = context(draw(1, 500))
		cx.pick = function(_, opts) return { next = function(_, cb)
			for _, item in opts.items do if item.tomorrow then cb(item, nil, cx) return end end
			error("Tomorrow option missing")
		end } end
		snoozeSession(cx, { "add", "--session", "s" .. draw(1, 99999) }, false)
		local runs = fake.runsOf("sterna_waiting.py")
		assert(#runs == 1 and fake.has(runs[1].argv, "--at=" .. tomorrow .. "T09:00:00"), "not the next local calendar date")
	end)

	generated("remote windows leave local actions alone and toast delivery survives leader changes", function(draw)
		local pane, n = draw(1, 500), draw(1, 10)
		local cx = context(pane)
		local actions = {}
		for i = 1, n do table.insert(actions, { id = "toast-" .. i, type = "toast", text = "message-" .. i }) end
		table.insert(actions, { id = "park", type = "park", pane = pane })
		fake.kv.waitingActions = actions
		cx.hosts.current = function() return { kind = "remote" } end
		local parked = 0
		cx.layout.park = function() parked += 1 return true end
		lead(cx)
		publishPanes(cx)
		assert(parked == 0 and #cx.toasts == 0 and fake.kv.waitingLeader == nil, "remote window carried out local work")
		assert(#fake.kv.waitingPanes.generated.panes == 0, "remote pane IDs escaped to the local daemon")
		cx.hosts.current = function() return { kind = "local" } end
		lead(cx)
		lead(cx) -- the first poll acquires the lease, the next carries leader-only work
		assert(parked == 1 and #cx.toasts == n, "local leader did not carry out the actions")
		table.clear(acted)
		runActions(cx, true)
		assert(#cx.toasts == n, "new leader repeated the same notifications")
		fake.kv.waitingActions = {}
		runActions(cx, true)
		assert(fake.kv.waitingToasts == nil, "completed notification IDs never retired")
		fake.kv["waitingTabs:generated"] = { 1 }
		local cleared = 0
		cx.layout.color_tab = function(_, id, color) assert(id == 1 and color == nil) cleared += 1 end
		cx.session.tabs = function() return { { id = 1, color = "yellow" } } end
		colorTabs(cx)
		assert(cleared == 1 and fake.kv["waitingTabs:generated"] == nil, "stale tab color ownership survived its last tab")
	end)

	generated("pane-close events and set-aside requests carry this daemon's scope", function(draw)
		local pane, daemon = draw(1, 500), "daemon-" .. draw(1, 999999)
		local cx = context(pane)
		fake.kv.summary = { daemon = daemon, waiting = { panes = { [tostring(pane)] = { record = true } } } }
		fake.handlers.pane_closed({ pane = pane }, cx)
		local events = matching("sterna_waiting.py", "pane_closed")
		assert(#events == 1 and events[1].argv[table.find(events[1].argv, "--daemon") + 1] == daemon, "pane close could end another daemon's wait")
		cx.prompt = function(_, opts) return { next = function(_, cb) cb("note-" .. draw(1, 9999), nil, cx) end } end
		cx.pick = function(_, opts) return { next = function(_, cb)
			for _, item in opts.items do if item.park == false then cb(item, nil, cx) return end end
			error("keep-open choice missing")
		end } end
		finishSetAside(cx, { pane = pane, cwd = "/work", label = "label-" .. draw(1, 9999), note = "" }, "time", { "--in", tostring(draw(1, 100)) .. "h" })
		local adds = matching("sterna_waiting.py", "add")
		assert(#adds == 1 and adds[1].argv[table.find(adds[1].argv, "--daemon") + 1] == daemon, "new pane wait had no daemon scope")
	end)

	generated("session-card snooze labels describe the generated eligible waits", function(draw, clock, _, realOs)
		local pane, session = draw(1, 500), "s" .. draw(1, 999999)
		local cx, waits, due = context(pane), {}, nil
		for i = 1, draw(1, 12) do
			local fired = draw(0, 1) == 1
			local eligible = fired and draw(0, 1) == 1
			local wait = {
				id = "w" .. i, kind = "time", state = if fired then "fired" else "waiting",
				ball = if eligible then "on_me" else "on_timer", snoozable = eligible,
				due_at = realOs.date("!%Y-%m-%dT%H:%M:%SZ", clock.wall + draw(-10000, 100000)),
			}
			table.insert(waits, wait)
			if eligible then due = wait.id end
		end
		fake.kv.waitingView = { sessions = { { pane = pane, session_id = session, live = true, waits = waits, has_record = true } } }
		fake.kv.summary = { waiting = { panes = { [tostring(pane)] = { session = session, wait = due } } } }
		openCard(cx, pane, session, true)
		assert(#cx.openedCards == 1, "eligible wait card did not render")
		local dock = fake.text(cx.openedCards[1].dock)
		assert((dock:find("Snooze 1d", 1, true) ~= nil) == (due ~= nil), "card omitted or mislabeled its day-long snooze")
		assert(not dock:find("+1 day", 1, true), "card still describes snoozing as incrementing a due date")
	end)
end)() end
