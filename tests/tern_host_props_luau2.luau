-- Generated regressions for the luau2 historical fix slice. Each seed owns its state.
do (function()
	local realOs = os
	local wall, mono = 2000000000, 100000
	local function fresh()
		fake.reset()
		table.clear(blocks)
		store.daemonId, store.daemonKnown, store.waitingSkipped = "local-daemon", true, nil
		store.waiting, store.waitingError, store.waitingHealth, store.waitingUncheckedSince = nil, nil, nil, nil
		store.waitingTicking, store.waitingAgain, store.waitingRecheck = false, false, false
		store.waitingSig, store.waitingActionsSig, store.summarySig = "", "", ""
		store.waitingActions, store.waitingAcking, store.paneGoneAt, store.jobEventAt, store.jobPending = {}, {}, {}, {}, {}
		store.panesListed, store.paneStates, store.livePanes, store.waitingMemo = false, {}, {}, nil
		store.parkedSeen, store.paneStatesSig = {}, ""
		store.waitingRaw, store.waitingAt, store.waitingAtMono = "", math.huge, math.huge
		store.menuRetryAt, store.lastPoke, store.lastGoto = nil, nil, nil
		store.usage, store.usageAt, store.fetching, store.fetchQueued, store.detected = nil, wall, false, nil, nil
		store.agents, store.diskSearches, store.scanning, store.scanRetryAt = { agents = {}, history = {} }, {}, false, 0
		store.helperSeq += 1
		prefs.noteDetected({ detected = {} }, store.helperSeq)
		fake.kv.settings = { usage = true, disabledProviders = {}, includeNonTern = true, includeUntracked = true }
	end
	local function prop(name, fn)
		check("luau2 host: " .. name, function()
			fake.seeds(function(seed)
				wall, mono = 2000000000 + seed * 10000, 100000 + seed * 100
				os = setmetatable({ time = function() return wall end, clock = function() return mono end }, { __index = realOs })
				fresh()
				fn(fake.rng(seed), seed)
			end, function()
				os = realOs
			end)
		end)
	end
	local function block(tab, filter)
		local cx = { pane = 900, toasts = {}, opened = {} }
		function cx.toast(_, ...) table.insert(cx.toasts, { ... }) end
		function cx.open(_, uri) table.insert(cx.opened, uri) end
		function cx.render() end
		function cx.exit() end
		return { cx = cx, tab = tab or "waiting", filter = filter or "", launched = {}, closed = false, peek = false }
	end
	local function view(sessions, panes, health)
		return { sessions = sessions or {}, panes = panes or {}, counts = {}, health = health or {} }
	end
	local function runs(verb)
		local out = {}
		for _, r in fake.runsOf("sterna_waiting.py") do
			if fake.has(r.argv, verb) then table.insert(out, r) end
		end
		return out
	end
	local function answer(run, data)
		local err = fake.answer(run, { stdout = fake.json(data) })
		assert(err == nil, err)
	end
	local function text(spans)
		local out = {}
		for _, s in spans do table.insert(out, if type(s) == "string" then s else s.args[1]) end
		return table.concat(out)
	end
	local function nodes(root, pred)
		local out = {}
		local function walk(v)
			if type(v) ~= "table" or v == fake.any then return end
			if v.ui and pred(v) then table.insert(out, v) end
			for _, x in v do walk(x) end
		end
		walk(root)
		return out
	end

	prop("never-checked health waits fifteen minutes and resets after a check [6248103]", function(r)
		applyWaiting(view(nil, nil, { checked_at = fake.NULL }))
		local start = wall
		for _, elapsed in { r(0, 899), 900, 901 + r(0, 5000) } do
			wall = start + elapsed
			applyWaiting(view(nil, nil, { checked_at = fake.NULL }))
			publishSummary()
			local shown = {}; waitingView(block(), wall, shown)
			local warning = fake.text(shown):find("Waits not checked since never", 1, true) ~= nil
			assert(warning == (elapsed > 900), "elapsed=" .. elapsed)
		end
		applyWaiting(view(nil, nil, { checked_at = "2033-05-18T03:33:20Z" }))
		applyWaiting(view(nil, nil, { checked_at = fake.NULL }))
		publishSummary()
		assert(not fake.text(fake.kv.summary):find("Waits not checked since never", 1, true), "old never-checked age survived a completed check")
	end)

	prop("waiting errors collapse whitespace and cap only the error [70252df]", function(r)
		local n = r(1, 240)
		local raw = " \t" .. string.rep("x", n) .. "\n  detail  \r "
		local normalized = string.rep("x", n) .. " detail"
		local expected = if #normalized <= 120 then normalized else string.sub(normalized, 1, 119) .. "…"
		applyWaiting(view(nil, nil, { error = raw }))
		publishSummary()
		local shown = {}; waitingView(block(), wall, shown)
		assert(fake.text(shown):find("⚠️ Waits not checked since never: " .. expected, 1, true), fake.text(shown))
	end)

	prop("daemon-scoped jobs finish even while skipped and disappearing panes settle once [832bbea,2104c2a]", function(r)
		local pane, foreign = r(1, 500), r(501, 1000)
		local skipped = r(0, 1) == 1
		store.waitingSkipped = if skipped then "another daemon" else nil
		local ownWait = { kind = "job", state = "waiting", condition = { pane = pane }, daemon = "local-daemon" }
		local foreignWait = { kind = "job", state = "waiting", condition = { pane = foreign }, daemon = "foreign" }
		store.waiting = view(nil, { { pane = foreign, daemon = "foreign", waits = { ownWait, foreignWait } } })
		fake.handlers.command_finished({ pane = foreign, status = 0 })
		assert(#runs("job_finished") == 0, "foreign pane ended a local wait")
		local status = r(0, 255)
		fake.handlers.command_finished({ pane = pane, status = status })
		local sent = runs("job_finished")
		assert(#sent == 1 and fake.has(sent[1].argv, tostring(status)) and fake.has(sent[1].argv, "local-daemon"))
		answer(sent[1], { ok = true })
		fake.handlers.pane_exited({ pane = pane, status = status })
		assert(#runs("job_finished") == 1, "command and pane exit sent duplicate completions")
		-- A wait added to a pane with a lost exit event must also finish, including the last pane.
		store.jobPending, store.jobEventAt = {}, {}
		reconcilePanes()
		mono += 20
		reconcilePanes()
		assert(#runs("pane_closed") == 0, "startup's empty listing was treated as closure")
		fake.panes = { { pane = pane } }; reconcilePanes()
		fake.panes = {}; reconcilePanes()
		mono += r(0, 9); reconcilePanes()
		assert(#runs("pane_closed") == 0, "closed before the grace period")
		mono += 10; reconcilePanes(); reconcilePanes()
		local closed = runs("pane_closed")
		assert(#closed == 1 and fake.has(closed[1].argv, tostring(pane)) and fake.has(closed[1].argv, "local-daemon"), "missing or foreign closure")
	end)

	prop("skipped daemons reload newly watched jobs without starting a tick [832bbea]", function(r, seed)
		fake.kv.settings.usage = false
		store.waitingSkipped, store.scanning = "foreign ticker", true
		local pane = r(1, 99999)
		local row = { pane = pane, daemon = "local-daemon", waits = { { kind = "job", state = "waiting" } } }
		fake.files[STATE_DIR .. "/waiting.stamp"] = "changed-" .. seed
		fake.files[WAITING_FILE] = fake.json({ actions = {} })
		fake.files[WAITING_VIEW_FILE] = fake.json(view(nil, { row }))
		ticks = 3; tick()
		assert(#runs("tick") == 0, "a foreign daemon's view refresh started a redundant tick")
		fake.handlers.command_finished({ pane = pane, status = seed })
		local sent = runs("job_finished")
		assert(#sent == 1 and fake.has(sent[1].argv, tostring(pane)), "changed view did not expose our newly watched job")
	end)

	prop("host leases and lost-pane ack retries ignore wall-clock jumps [ed214ca]", function(r)
		for _, left in { -r(1, 100), 0, r(1, 30), 31 + r(0, 10000) } do
			store.waitingTicking = false
			fake.kv.waitingLeader = { key = "window", expires = mono + left }
			waitingTick()
			local sent = runs("tick")
			assert(fake.has(sent[#sent].argv, "--window") == (left > 0 and left <= 30), "lease left=" .. left)
		end
		fresh()
		store.panesListed = true
		store.waitingActions = { { id = "a", type = "park", pane = r(1, 500) } }
		reconcilePanes()
		local sent = runs("ack")
		assert(#sent == 1)
		assert(fake.answer(sent[1], { status = 1 }) == nil)
		wall -= r(10000, 1000000); mono += 29
		reconcilePanes(); assert(#runs("ack") == 1, "retry before 30 monotonic seconds")
		mono += 1; reconcilePanes(); assert(#runs("ack") == 2, "wall rollback stalled retry")
	end)

	prop("timed ticks survive either wall rollback or system sleep [ed214ca]", function(r)
		for _, asleep in { false, true } do
			fresh()
			fake.kv.settings.usage = false
			ticks = 0
			local delay = r(1, 600)
			store.waitingAt, store.waitingAtMono = wall + delay, mono + delay
			if asleep then wall += delay else wall -= r(100, 100000); mono += delay end
			tick()
			assert(#runs("tick") == 1, "a due tick stalled after a clock discontinuity")
		end
	end)

	prop("failed menu loads retry on monotonic time [ed214ca]", function(r)
		fake.kv.settings.usage = false
		store.scanning = true
		store.loadMenu()
		assert(fake.answer(runs("menu")[1], { status = 1, stderr = "menu unavailable" }) == nil)
		wall -= r(100, 1000000); mono += 59
		ticks = 3; tick()
		assert(#runs("menu") == 1, "menu retry ran before its backoff")
		mono += 1
		ticks = 7; tick()
		assert(#runs("menu") == 2, "wall rollback stalled the menu retry")
	end)

	prop("actions queued during a tick trigger exactly one bounded recheck [7a9ddee]", function(r, seed)
		waitingTick()
		local actions = {}
		for i = 1, r(1, 8) do table.insert(actions, { id = "a-" .. seed .. "-" .. i, type = "toast", text = "ready" }) end
		fake.files[WAITING_FILE] = fake.json({ actions = actions })
		answer(runs("tick")[1], { view = view(), actions = {}, next_tick_s = 300 })
		assert(#runs("tick") == 2, "the concurrent writer's actions wait for a later timed tick")
		answer(runs("tick")[2], { view = view(), actions = actions, next_tick_s = 300 })
		assert(#runs("tick") == 2 and #fake.kv.waitingActions == #actions, "recheck loops or loses actions")
	end)

	prop("pooled graph exists only with every account's history [59d9b15]", function(r)
		store.helperSeq += 1; prefs.noteDetected({ detected = { { id = "claude", name = "Claude" } } }, store.helperSeq)
		local records, weighted, weights = {}, 0, 0
		local count, missing = r(2, 6), r(1, 2)
		for i = 1, count do
			local pct, weight = r(0, 100), r(1, 20)
			weighted += pct * weight; weights += weight
			table.insert(records, { id = "claude", ok = true, planWeight = weight, accountEmail = "a" .. i,
				primary = { windowMinutes = 300, usedPercent = pct, runs = { { wall - 18000, wall, pct, fake.NULL } } } })
		end
		local complete = usageWidgets({ providers = records }, wall).claude
		assert(complete.series and #complete.series >= 2, "complete pool has no graph")
		local expected = math.floor(weighted / weights * 10 + 0.5) / 1000
		for _, y in complete.series do assert(math.abs(y - expected) < 1e-9, "incorrect weighted history") end
		records[missing].primary.runs = if r(0, 1) == 0 then {} else fake.NULL
		local incomplete = usageWidgets({ providers = records }, wall).claude
		assert(incomplete.series == nil, "partial pool graphed fewer accounts than the ring")
		assert(math.abs(incomplete.value - weighted / weights / 100) < 1e-9, "missing history changed the ring")
	end)

	prop("superseded cache reads cannot resurrect removed accounts [1222237]", function(r, seed)
		local count, pct = r(2, 6), r(0, 100)
		for _ = 1, count do readUsageCache(false) end
		local reads = fake.runsOf("sterna_fetch.py")
		assert(#reads == count)
		local current = {
			cacheOnly = true, detected = { { id = "claude", name = "Claude" } },
			providers = { { id = "claude", ok = true, accountEmail = "current-" .. seed,
				cachedAt = "2030-01-01T00:00:00Z", primary = { usedPercent = pct, windowMinutes = 300 } } },
		}
		answer(reads[count], current)
		for i = count - 1, 1, -1 do
			answer(reads[i], {
				cacheOnly = true,
				detected = { { id = "claude", name = "Claude" }, { id = "codex", name = "Codex" } },
				providers = {
					{ id = "claude", ok = true, accountEmail = "removed-" .. i,
						cachedAt = "2035-01-01T00:00:00Z", primary = { usedPercent = (pct + 50) % 101, windowMinutes = 300 } },
					{ id = "codex", ok = true, cachedAt = "2035-01-01T00:00:00Z", primary = { usedPercent = 80, windowMinutes = 300 } },
				},
			})
			assert(fake.kv.summary.usage.codex == nil, "old read resurrected a removed provider")
			assert(math.abs(fake.kv.summary.usage.claude.value - pct / 100) < 1e-9, "old measurement replaced a newer login view")
		end
	end)

	prop("unused windows distinguish measured zero from unknown [32ac8e5,7a9ddee]", function(r)
		local minutes = r(1, 20000)
		for _, measured in { 0, r(1, 100), fake.NULL } do
			local node = windowRow("w", "Window", { usedPercent = measured, windowMinutes = minutes }, wall, false, nil, "")
			assert((fake.text(node):find("not started", 1, true) ~= nil) == (measured == 0))
		end
		local node = windowRow("w", "Window", { usedPercent = 0, windowMinutes = minutes, resetDescription = "resets later" }, wall, false, nil, "")
		assert(not fake.text(node):find("not started", 1, true), "explicit reset description lost")
	end)

	prop("failed focus requests only the specific Tern recovery [e526995,70f49d3]", function(r)
		for _, case in { { 4, "host=tern", "tern", true }, { 1, "host=tern", "tern", false }, { 4, "host=kitty", "tern", false }, { 4, "host=tern", "kitty", false } } do
			fresh()
			local pane = r(1, 100000)
			fake.panes = { { pane = pane } }
			local b = block("agents")
			focusRecord(b, { sessionId = "s" .. pane, host = case[3], ternPane = pane })
			local sent = fake.runsOf("sterna_focus.py")
			local msg = "couldn't focus " .. case[2] .. "\nextra diagnostic"
			assert(fake.answer(sent[1], { status = case[1], stderr = msg }) == nil)
			local req = fake.kv.waitingRequest
			assert((req ~= nil) == case[4], "unrelated focus failure entered unpark path")
			if req then assert(req.target == pane and req.error == "couldn't focus " .. case[2]) end
		end
	end)

	prop("Resume is single-flight through its cooldown; gone panes cannot open [7a9ddee]", function(r)
		local row = { session_id = "s" .. r(1, 99999), live = false }
		local b = block()
		waitingOpen(b, row); waitingOpen(b, row)
		assert(#runs("resume") == 1, "double resume while pending")
		answer(runs("resume")[1], { ok = true, command = "omp --resume " .. row.session_id, cwd = "/work" })
		for _ = 1, r(2, 8) do waitingOpen(b, row) end
		assert(#runs("resume") == 1, "double resume after success")
		mono += 59; wall -= r(100, 10000); waitingOpen(b, row)
		assert(#runs("resume") == 1, "cooldown ended early")
		mono += 1; waitingOpen(b, row); assert(#runs("resume") == 2, "cooldown never ended")
		fake.kv.waitingRequest = nil
		local toasts = #b.cx.toasts
		waitingRequest(b, { op = "open", target = r(1, 1000) })
		assert(fake.kv.waitingRequest == nil and #b.cx.toasts == toasts + 1, "opening a vanished pane stole focus")
	end)

	prop("filter spaces and clear preserve the chosen session [a9a4e0e,bc8958f,8c6c835]", function(r)
		local agents = {}
		for i = 1, r(3, 10) do table.insert(agents, { provider = "omp", host = "tern", sessionId = "s" .. i, windowTitle = "title" .. i, state = "idle", stateChangedAt = (wall - i) * 1000, cwd = "/work" }) end
		store.agents = { agents = agents, history = {} }
		local target = agents[r(2, #agents)]
		local b = block("agents", target.windowTitle)
		local api = fake.blocks.dashboard
		assert(selected(b).record.sessionId == target.sessionId)
		api.key(b, { name = "space" }, b.cx)
		assert(b.filter == target.windowTitle .. " " and not b.peek, "space toggled conversation during filtering")
		if r(0, 1) == 0 then api.key(b, { name = "escape" }, b.cx) else act(b, "clear") end
		assert(b.filter == "" and selected(b).record.sessionId == target.sessionId, "clear jumped back to first session")
		api.key(b, { name = "space" }, b.cx); assert(b.peek, "unfiltered space does not peek")
		b.filter, b.peek = "", false
		api.key(b, { name = "paste", text = string.rep(" ", r(1, 10)) .. "\t" .. target.windowTitle }, b.cx)
		assert(b.filter == target.windowTitle, "query begins with whitespace")
	end)

	prop("snippets expose every query word and elide long gaps between initials [ccf981f,8c6c835,1009f4d]", function(r)
		local words, segments = {}, {}
		for i = 1, r(2, 5) do
			local word = "needle" .. i .. "z" .. r(1, 9999)
			table.insert(words, word); table.insert(segments, word .. " " .. string.rep("x", r(200, 400)))
		end
		local row = { windowTitle = "ordinary", lastPrompt = table.concat(segments, " ") }
		local q = table.concat(words, " ")
		assert(recordMatches(row, q))
		local parts = filterSnippet(row, q)
		assert(parts and #parts == 1)
		local shown = text(parts[1].spans)
		for _, word in words do assert(shown:find(word, 1, true), "missing " .. word) end
		assert(utf8.len(shown) <= 120 + #q + 6 * #words, "excerpt context grows with the query count")
		local long = "Alpha" .. string.rep(if r(0, 1) == 0 then "x" else "é", r(200, 900)) .. " Beta"
		local initials = filterSnippet({ windowTitle = "ordinary", lastPrompt = long }, "ab")
		assert(initials and text(initials[1].spans):find("…", 1, true), "long word between initials was not cut")
		assert(utf8.len(text(initials[1].spans)) < 180, "long initials excerpt exceeds the shared budget or splits UTF-8")
		local onlyTools = { windowTitle = "ordinary", recent = { { kind = "tools", text = q, role = "assistant" } } }
		assert(not recordMatches(onlyTools, q) and filterSnippet(onlyTools, q) == nil, "tools-only text matched")
		onlyTools.recent[2] = { role = "assistant", text = q }
		assert(recordMatches(onlyTools, q) and filterSnippet(onlyTools, q) ~= nil, "actual conversation lost")
		local folder = { windowTitle = "ordinary", cwd = "/home/test/code/project" .. r(1, 9999) }
		for _, path in { folder.cwd, (folder.cwd:gsub("^/home/test", "~")) } do
			local found = filterSnippet(folder, path)
			assert(recordMatches(folder, path) and found and text(found[1].spans):find(path, 1, true), "folder not found by " .. path)
		end
	end)

	prop("conversation matches occupy a separate visible line for long rows [d26cdc1]", function(r)
		local word = "hiddenmatch" .. r(1, 99999)
		local row = { provider = "omp", sessionId = "s", host = "tern", state = "working", windowTitle = string.rep("long title ", r(20, 50)), cwd = "/work", recent = { { role = "user", text = word } } }
		store.agents = { agents = { row }, history = {} }
		local rendered = agentsView(block("agents", word), wall * 1000)
		local snippets = nodes(rendered, function(n) return n.p and n.p.role == "sterna.snippet" end)
		assert(#snippets == 1 and fake.text(snippets[1]):find(word, 1, true), "match squeezed into the title detail")
		local lines = nodes(snippets[1], function(n) return n.ui == "node" and n.args[1] == "text" and n.args[2].lines == 2 end)
		assert(#lines == 1, "snippet cannot use its own two-line area")
	end)

	prop("hide-old retains busy sessions and filtered discoveries [0579a44]", function(r)
		fake.kv.settings.hideOld = true
		local agents, expected, totalOld = {}, {}, 0
		local states = { "working", "blocked", "idle", "untracked" }
		for i = 1, r(4, 20) do
			local state, age = states[r(1, #states)], r(1, 172800)
			if i <= 4 then state, age = states[i], 86401 end
			local row = { provider = "omp", host = "tern", state = state, stateChangedAt = (wall - age) * 1000, sessionId = "s" .. i, windowTitle = "findall", cwd = "/work" }
			table.insert(agents, row)
			local hidden = age > 86400 and state ~= "working" and state ~= "blocked"
			if hidden then totalOld += 1 else expected[row.sessionId] = true end
		end
		store.agents = { agents = agents, history = {} }
		local found = {}
		for _, group in agentRows("") do for _, row in group.rows do found[row.sessionId] = true end end
		assert(tern.json.encode(found) == tern.json.encode(expected), "wrong sessions hidden")
		assert(oldCount() == totalOld)
		local n = 0
		for _, group in agentRows("findall") do n += #group.rows end
		assert(n == #agents, "filter ignored hidden sessions")
	end)

	prop("waiting details name manual waits and never hide later threads [7a90d4c,7a9ddee]", function(r)
		local threads = { "✅ first" }
		for i = 2, r(2, 8) do table.insert(threads, "🔧 thread-" .. i .. "-" .. r(1, 999)) end
		local row = { pane = r(1, 1000), label = "test", headline = "✅ first", threads = threads, ball = "on_machine" }
		store.waiting = view(nil, { row })
		local rendered = {}
		waitingView(block(), wall, rendered)
		local shown = fake.text(rendered)
		for i = 2, #threads do assert(shown:find(threads[i], 1, true), "headline hid thread " .. i) end
		assert(shown:find("Manual wait…", 1, true), "manual wait button uses an ambiguous name")
	end)

	prop("Card keyboard hints exist exactly where a selected card can open [7a9ddee]", function(r)
		local pane = r(1, 99999)
		for _, provider in { "omp", "claude" } do
			store.agents = { agents = { { provider = provider, sessionId = "s", ternPane = pane, host = "tern", state = "idle", windowTitle = "test" } }, history = {} }
			local shown = fake.text(dockView(block("agents"), wall))
			assert((shown:find("shift+enter", 1, true) ~= nil) == (provider == "omp"), "Card shortcut shown without an Agents card")
			assert(not fake.text(dockView(block("history"), wall)):find("shift+enter", 1, true), "History advertised a nonexistent card")
		end
		for _, live in { false, true } do
			store.waiting = view({ { session_id = "s", pane = pane, daemon = "local-daemon", live = live, ball = "on_machine" } })
			store.waitingMemo = nil
			local shown = fake.text(dockView(block(), wall))
			assert((shown:find("shift+enter", 1, true) ~= nil) == live, "Waiting card hint ignores liveness")
		end
	end)

	prop("host navigation and focus preserve remote pane high bits [2593d4e]", function(r, seed)
		local low = r(1, 99999)
		local high = low + 2 ^ 44
		local lowBlock, highBlock = block("agents"), block("agents")
		blocks[low], blocks[high] = lowBlock, highBlock
		fake.kv.goto = { pane = high, tab = "history", seq = seed }
		applyGoto()
		assert(lowBlock.tab == "agents" and highBlock.tab == "history", "navigation matched another pane's low bits")
		fake.kv.focus = high
		local lowRow = { provider = "omp", sessionId = "local", ternPane = low }
		local highRow = { provider = "omp", sessionId = "remote", ternPane = high }
		assert(focusedKey({ lowRow, highRow }) == recordKey(highRow), "focused session identity discarded remote high bits")
	end)

	prop("same-measurement cache rereads replace login rosters and rotation [e7ce390]", function(r, seed)
		local at = realOs.date("!%Y-%m-%dT%H:%M:%SZ", wall - r(1, 20))
		local old, current, expected, availability = {}, {}, 0, {}
		for i = 1, r(2, 6) do
			local email, pct = "current-" .. seed .. "-" .. i, r(0, 100)
			table.insert(old, { id = "claude", ok = true, cachedAt = at, accountEmail = "removed-" .. i,
				primary = { usedPercent = (pct + 50) % 101, windowMinutes = 300 } })
			table.insert(current, { id = "claude", ok = true, cachedAt = at, accountEmail = email,
				primary = { usedPercent = pct, windowMinutes = 300 } })
			availability[email] = if r(0, 1) == 0 then "open" else "blocked"
			expected += pct
		end
		readUsageCache(false)
		answer(fake.runsOf("sterna_fetch.py")[1], {
			cacheOnly = true, providers = old, detected = { { id = "claude", name = "Claude" } },
		})
		readUsageCache()
		answer(fake.runsOf("sterna_fetch.py")[2], {
			cacheOnly = true, providers = current, detected = { { id = "claude", name = "Claude" } },
			claudeRotation = { accountAvailability = availability },
		})
		assert(math.abs(fake.kv.summary.usage.claude.value - expected / #current / 100) < 1e-9, "equal measurement pinned the old roster")
		local shown = fake.text(providerCards(store.usage, wall))
		for _, rec in current do
			local marker = if availability[rec.accountEmail] == "open" then "🟢 " else "🔒 "
			assert(shown:find(marker .. rec.accountEmail, 1, true), "cache reread lost current login or rotation")
		end
		assert(not shown:find("removed-", 1, true), "removed cached account still shown")
	end)

	prop("cache metadata updates preserve fresh readings and refetch changed login scopes [e7ce390]", function(r, seed)
		for _, changed in { false, true } do
			fresh()
			local records, cached, scopes, rotations, means = {}, {}, {}, {}, {}
			local changedId = if r(0, 1) == 0 then "claude" else "codex"
			for _, id in { "claude", "codex" } do
				local available, total = {}, 0
				scopes[id] = if changed and id == changedId then "new-" .. id else "old-" .. id
				for i = 1, r(2, 5) do
					local email, pct = id .. "-" .. seed .. "-" .. i, r(0, 100)
					total += pct
					table.insert(records, { id = id, ok = true, accountEmail = email, sourceScope = "old-" .. id,
						cachedAt = realOs.date("!%Y-%m-%dT%H:%M:%SZ", wall - 5),
						primary = { usedPercent = pct, windowMinutes = 300 } })
					table.insert(cached, { id = id, ok = true, accountEmail = email, sourceScope = scopes[id],
						cachedAt = realOs.date("!%Y-%m-%dT%H:%M:%SZ", wall - 90),
						primary = { usedPercent = (pct + 50) % 101, windowMinutes = 300 } })
					available[email] = if r(0, 1) == 0 then "open" else "blocked"
				end
				rotations[id] = { accountAvailability = available }
				local n = 0
				for _, rec in records do if rec.id == id then n += 1 end end
				means[id] = total / n / 100
			end
			store.usage = { providers = records }
			readUsageCache()
			answer(fake.runsOf("sterna_fetch.py")[1], {
				cacheOnly = true, providers = cached, scopes = scopes,
				detected = { { id = "claude", name = "Claude" }, { id = "codex", name = "Codex" } },
				claudeRotation = rotations.claude, codexRotation = rotations.codex,
			})
			local fetches = 0
			for _, run in fake.runsOf("sterna_fetch.py") do
				if not fake.has(run.argv, "--cache-only") then fetches += 1 end
			end
			assert(fetches == (if changed then 1 else 0), "scope change did not request exactly one replacement fetch")
			local shown = fake.text(providerCards(store.usage, wall))
			for _, rec in records do
				if changed and rec.id == changedId then
					assert(not shown:find(rec.accountEmail, 1, true), "changed-scope account retained")
				else
					local marker = if rotations[rec.id].accountAvailability[rec.accountEmail] == "open" then "🟢 " else "🔒 "
					assert(shown:find(marker .. rec.accountEmail, 1, true), "fresh reading lost new rotation metadata")
					assert(math.abs(fake.kv.summary.usage[rec.id].value - means[rec.id]) < 1e-9, "older cache replaced the fresh reading")
				end
			end
		end
	end)

	prop("late source readings stay last-known even when error-free and freshly cached [889f763]", function(r)
		local refresh = r(60, 600)
		for _, sourceStale in { false, true } do
			for _, failed in { false, true } do
				for _, age in { r(1, 2 * refresh), 2 * refresh + 30, 2 * refresh + r(31, 300) } do
					fresh()
					fake.kv.settings.refreshSeconds = refresh
					readUsageCache(false)
					answer(fake.runsOf("sterna_fetch.py")[1], {
						cacheOnly = true, detected = { { id = "zai", name = "z.ai" } },
						providers = { { id = "zai", ok = true, stale = true, sourceStale = sourceStale,
							refreshError = if failed then "refresh failed" else "",
							cachedAt = realOs.date("!%Y-%m-%dT%H:%M:%SZ", wall - age),
							primary = { usedPercent = r(1, 90), windowMinutes = 300 } } },
					})
					local stale = sourceStale or failed or age > 2 * refresh + 30
					local shown = fake.text(providerCards(store.usage, wall))
					assert((shown:find("Last known usage", 1, true) ~= nil) == stale, "cache freshness overrode source freshness")
					assert((fake.kv.summary.usage.zai.tone == "muted") == stale, "widget promoted a last-known reading")
				end
			end
		end
	end)
end)() end
