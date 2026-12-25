-- Checks of tern/host.luau, appended to it by tests/test_tern_luau.py after
-- tests/tern_fake.luau: they see its top-level locals. Inside a function, as
-- the main chunk is at Luau's 200-local limit.

do (function()
	local function fresh(daemon: string?, skipped: string?)
		fake.reset()
		store.daemonId, store.daemonKnown, store.waitingSkipped = daemon, true, skipped
		store.waiting, store.waitingTicking, store.waitingAgain, store.waitingRecheck = nil, false, false, false
		store.paneStates, store.panesListed, store.waitingMemo = {}, false, nil
		store.jobEventAt, store.paneGoneAt, store.jobPending = {}, {}, {}
		store.scanning, store.scanRetryAt, store.waitingRaw = false, 0, ""
		store.agents, store.agentsRaw, store.waitingAgents = nil, "", ""
		store.summarySig, store.sidebarSig, store.sidebarDirty = "", nil, true
		store.sidebarOpen = false
		store.helperSeq += 1
		prefs.noteDetected({ detected = {} }, store.helperSeq)
		store.detected, store.fetching, store.fetchQueued, store.usage = nil, false, nil, nil
	end

	local function scan(agents: { any })
		fake.files[AGENTS_FILE] = fake.json({ agents = agents, updatedAt = os.time() * 1000 })
		ticks = 3
		tick()
	end

	check("agent previews sort by conversation, not scan time or background tools", function()
		fresh()
		fake.kv.waitingPanes = { w = { at = os.clock(), sidebar = true } }
		scan({
			{ host = "tern", ternPane = 1, sessionId = "old", state = "working", updatedAt = 900, stateChangedAt = 800,
				recent = { { role = "user", ts = 100 }, { role = "assistant", kind = "tools", ts = 700 } } },
			{ host = "tern", ternPane = 2, sessionId = "unknown", state = "blocked" },
			{ host = "tern", ternPane = 3, sessionId = "fallback", state = "idle", stateChangedAt = 200 },
			{ host = "tern", ternPane = 4, sessionId = "reply", state = "idle", recent = { { role = "assistant", ts = 300 } } },
		})
		local rows = fake.kv.sidebarRows
		assert(rows[1].session == "reply" and rows[2].session == "fallback")
		assert(rows[3].session == "old" and rows[4].session == "unknown")
	end)

	check("the first host tick offers sorted agents before any sidebar opens", function()
		fresh()
		fake.files[AGENTS_FILE] = fake.json({ updatedAt = os.time() * 1000, agents = {
			{ host = "tern", ternPane = 1, sessionId = "a", state = "idle", windowTitle = "First", stateChangedAt = 10 },
			{ host = "tern", ternPane = 2, sessionId = "b", state = "working", windowTitle = "Latest", stateChangedAt = 20,
				cwd = "/src/app", recap = "Private recap" },
		} })
		ticks = 0
		tick()
		local rows = fake.kv.sidebarRows
		assert(#rows == 2 and rows[1].title == "Latest" and rows[1].folder == "app" and rows[1].state == "working")
		assert(not rows[1].summary and rows[2].title == "First")
		assert(#fake.runsOf("sterna_agents.py") == 0, "fresh data started a second scan")
	end)

	check("a cold scan supplies an open sidebar without another host tick", function()
		fresh()
		fake.kv.waitingPanes = { w = { at = os.clock(), sidebar = true } }
		ticks = 0
		tick()
		fake.files[AGENTS_FILE] = fake.json({ agents = {
			{ host = "tern", ternPane = 3, sessionId = "a", state = "idle", windowTitle = "New", recap = "Ready" },
		} })
		assert(not fake.answer(fake.runsOf("sterna_agents.py")[1], { status = 0 }))
		assert(fake.kv.sidebarRows[1].title == "New" and fake.kv.sidebarRows[1].summary == "Ready")
	end)

	check("sidebar previews follow the last live window lease, independently of dashboard counts", function()
		fresh()
		local windows = {
			hidden = { at = os.clock(), sidebar = false },
			stale = { at = os.clock() - 31, sidebar = true },
			future = { at = os.clock() + 60, sidebar = true },
		}
		fake.kv.waitingPanes = windows
		local agent = { host = "tern", ternPane = 1, sessionId = "s", state = "idle", lastPrompt = string.rep("x", 130) }
		scan({ agent })
		assert(fake.kv.summary.agentRows == nil and fake.kv.summary.counts.idle == 1)
		assert(fake.kv.sidebarRows[1].pane == 1 and not string.find(tern.json.encode(fake.kv.sidebarRows), "xxxx", 1, true))
		windows.first = { at = os.clock(), sidebar = true }
		tick()
		local row = fake.kv.sidebarRows[1]
		assert(row.title ~= agent.lastPrompt and row.summary == nil, "the clipped title repeated its prompt in the tooltip")
		local revision = fake.kv.sidebarRevision
		windows.second = { at = os.clock(), sidebar = true }
		windows.first.sidebar = false
		scan({ agent })
		assert(fake.kv.sidebarRows and revision ~= nil and fake.kv.sidebarRevision == revision, "unchanged rows invalidated")
		agent.windowTitle = "Another title"
		scan({ agent })
		assert(fake.kv.sidebarRows[1].summary == "Last prompt: " .. agent.lastPrompt and fake.kv.sidebarRevision ~= revision)
		windows.second.at = os.clock() - 31
		tick()
		assert(fake.kv.sidebarRows[1].title == "Another title" and not fake.kv.sidebarRows[1].summary)
	end)

	check("colliding pane numbers only match this daemon's agents in the sidebar and set-aside", function()
		fresh("321-100")
		fake.kv.waitingPanes = { w = { at = os.clock(), sidebar = true } }
		local mine = { host = "tern", ternPane = 7, sessionId = "mine", state = "idle", ancestorPids = { 12, 321, 85 } }
		local other = { host = "tern", ternPane = 7, sessionId = "other", state = "idle", ancestorPids = { 33, 3210, 85 } }
		scan({ mine, other })
		assert(fake.kv.summary.counts.idle == 2, "foreign agents disappeared from the global count")
		assert(#fake.kv.sidebarRows == 1 and fake.kv.sidebarRows[1].session == "mine")
		assert(fake.kv.paneSessions["7"].session == "mine")
		mine.ancestorPids = other.ancestorPids
		scan({ mine, other })
		assert(tern.json.encode(fake.kv.sidebarRows) == "[]" and not fake.kv.paneSessions["7"], "pane retained a foreign session")
	end)

	local function detect(ids: { string })
		local list = {}
		for _, id in ids do
			table.insert(list, { id = id, name = if id == "github-copilot" then "GitHub Copilot" else id })
		end
		store.helperSeq += 1
		prefs.noteDetected({ detected = list }, store.helperSeq)
	end

	local function fetchRuns(): { any }
		local out = {}
		for _, r in fake.runsOf("sterna_fetch.py") do
			if not fake.has(r.argv, "--cache-only") then
				table.insert(out, r)
			end
		end
		return out
	end

	local function view(fields: any): any
		return { sessions = fields.sessions or {}, panes = fields.panes or {}, counts = {}, health = {} }
	end

	local function jobRow(pane: number, daemon: string?): any
		return { pane = pane, daemon = daemon, waits = { { kind = "job", state = "waiting", condition = { pane = pane } } } }
	end

	local function fakeBlock(): any
		local cx = { pane = 99, toasts = {} :: { any } }
		function cx.toast(self, ...)
			table.insert(self.toasts, { ... })
		end
		function cx.open() end
		function cx.render() end
		return { cx = cx, launched = {}, closed = false }
	end

	local function eventRuns(kind: string): { any }
		local out = {}
		for _, r in fake.runsOf("sterna_waiting.py") do
			if fake.has(r.argv, "event") and fake.has(r.argv, kind) then
				table.insert(out, r)
			end
		end
		return out
	end

	check("ours: a row is this daemon's by its stamp, else while this daemon ticks", function()
		fresh("d1")
		assert(ours({ daemon = "d1" }), "stamped with our id")
		assert(not ours({ daemon = "d2" }), "stamped with another daemon's id")
		assert(ours({}), "unstamped while we tick")
		assert(not ours({ daemon = "d1" }, { daemon = "d2" }), "the wait's stamp wins over the row's")
		fresh("d1", "another daemon ticks")
		assert(not ours({}), "unstamped while another daemon ticks")
		assert(ours({ daemon = "d1" }), "stamped ours while another daemon ticks")
		fresh(nil)
		store.daemonKnown = false
		assert(not ours({ daemon = "d1" }), "a stamp counts as nobody's until the id is known")
	end)

	check("jobPanes: only this daemon's job waits", function()
		fresh("d1")
		local panes = jobPanes(view({ panes = { jobRow(3, "d2"), jobRow(4, "d1"), jobRow(5) } }))
		assert(not panes[3] and panes[4] and panes[5], "panes " .. tern.json.encode(panes))
	end)

	check("waitingPanes: leaves out another daemon's rows", function()
		fresh("d1")
		store.waiting = view({
			panes = { { pane = 3, daemon = "d2", status = "x" }, { pane = 4, daemon = "d1", status = "y" }, { pane = 5, status = "z" } },
			sessions = { { pane = 6, daemon = "d2", live = true, session_id = "s6" } },
		})
		local panes = waitingPanes()
		assert(panes["3"] == nil and panes["6"] == nil, "a foreign row's pane listed")
		assert(panes["4"] ~= nil and panes["5"] ~= nil, "our rows missing")
	end)

	check("cardPane: a foreign row has no card pane", function()
		fresh("d1")
		assert(cardPane({ pane = 4, daemon = "d1" }, true) == 4, "our pane row")
		assert(cardPane({ pane = 4, daemon = "d2" }, true) == nil, "a foreign pane row")
		assert(cardPane({ pane = 4, daemon = "d2", session_id = "s", live = true }, true) == nil, "a foreign session row")
	end)

	check("waitingGroups: a foreign row's state is open", function()
		fresh("d1")
		store.panesListed = true
		store.paneStates = { [4] = "running" }
		local mine = { pane = 4, ball = "on_me", daemon = "d1" }
		local foreign = { pane = 4, ball = "on_me", daemon = "d2" }
		local gone = { pane = 8, ball = "on_me", daemon = "d1" }
		store.waiting = view({ panes = { mine, foreign, gone } })
		local states = {}
		for _, g in waitingGroups("") do
			for _, r in g.rows do
				states[r.daemon .. ":" .. r.pane] = g.states[r]
			end
		end
		assert(states["d1:4"] == "running", "ours: " .. tostring(states["d1:4"]))
		assert(states["d2:4"] == "open", "foreign: " .. tostring(states["d2:4"]))
		assert(states["d1:8"] == "closed", "ours gone: " .. tostring(states["d1:8"]))
	end)

	check("waitingOpen: a foreign row targets none of this daemon's panes", function()
		fresh("d1")
		fake.panes = { { pane = 4 } }
		local b = fakeBlock()
		waitingOpen(b, { pane = 4, daemon = "d2", session_id = "s", live = true })
		assert(fake.kv.waitingRequest == nil, "requested " .. tern.json.encode(fake.kv.waitingRequest))
		assert(#fake.runsOf("sterna_focus.py") == 1, "a foreign live session is focused where it runs")
		waitingOpen(b, { pane = 4, daemon = "d2" })
		assert(fake.kv.waitingRequest == nil, "requested a foreign pane row")
		assert(#b.cx.toasts == 1, "a foreign pane row says why nothing opens")
		waitingOpen(b, { pane = 4, daemon = "d1" })
		assert(fake.kv.waitingRequest and fake.kv.waitingRequest.target == 4, "our pane row opens")
	end)

	check("dashboard Stop sends only wait identities for confirmation", function()
		fresh("d1")
		waitingAct(fakeBlock(), "wait_stop", { session_id = "s", waits = {
			{ id = "a", report = "private" }, { id = "b", condition = { command = "private" } },
		} })
		local request = fake.kv.waitingRequest
		assert(request.op == "stop" and table.concat(request.args, " ") == "stop --session s --all")
		assert(tern.json.encode(request.waits) == '[{"id":"a"},{"id":"b"}]')
	end)

	check("dashboard buttons open the request link only with a window on this machine", function()
		fresh("d1")
		local function stop(): any
			local b = fakeBlock()
			b.cx.links = {}
			function b.cx.open(_, url: string)
				table.insert(b.cx.links, url)
			end
			waitingAct(b, "wait_stop", { session_id = "s", waits = { { id = "a" } } })
			assert(fake.kv.waitingRequest.op == "stop", "a window's poll can still take it up")
			return b.cx
		end
		local away = stop()
		assert(#away.links == 0 and #away.toasts == 1, "handed the link to the system")
		fake.kv.waitingLeader = { key = "w", expires = os.clock() + 10 }
		local here = stop()
		assert(here.links[1] == "sterna://request" and #here.toasts == 0)
		fake.kv.waitingLeader = { key = "w", expires = os.clock() - 1 }
		assert(#stop().links == 0, "a closed window's lease counts as none")
	end)

	check("a failed focus keeps its reason when no window on this machine can take the request", function()
		fresh("d1")
		fake.panes = { { pane = 7 } }
		local function fail(): any
			fake.runs = {}
			local b = fakeBlock()
			b.cx.links = {}
			function b.cx.open(_, url: string)
				table.insert(b.cx.links, url)
			end
			focusRecord(b, { sessionId = "s", host = "tern", ternPane = 7 })
			fake.answer(fake.runsOf("sterna_focus.py")[1], { status = 4, stderr = "host=tern: tern focus timed out" })
			return b.cx
		end
		local away = fail()
		assert(#away.links == 0 and #away.toasts == 1)
		assert(string.find(tern.json.encode(away.toasts[1]), "tern focus timed out", 1, true), "hid the reason")
		fake.kv.waitingLeader = { key = "w", expires = os.clock() + 10 }
		local here = fail()
		assert(here.links[1] == "sterna://request" and #here.toasts == 0, "the window reports it")
	end)

	check("job_finished: a failed send is dropped once no wait watches the pane", function()
		fresh("d1")
		fake.panes = { { pane = 7 } }
		store.waiting = view({ panes = { jobRow(7, "d1") } })
		fake.handlers.command_finished({ pane = 7, status = 0 })
		assert(fake.answer(eventRuns("job_finished")[1], { status = 1 }) == nil)
		store.waiting = view({})
		reconcilePanes()
		store.waiting = view({ panes = { jobRow(7, "d1") } })
		reconcilePanes()
		assert(#eventRuns("job_finished") == 1, "resent after the wait was gone")
	end)

	check("measuredAt: the oldest of the enabled providers' newest readings", function()
		fresh("d1")
		fake.kv.settings = { disabledProviders = { "zai" } }
		detect({ "claude", "codex", "zai" })
		local snap = { providers = {
			{ id = "claude", cachedAt = "2026-01-01T00:00:10Z" },
			{ id = "claude", cachedAt = "2026-01-01T00:00:30Z" },
			{ id = "codex", updatedAt = "2026-01-01T00:00:20Z" },
			{ id = "zai", cachedAt = "2026-01-01T00:05:00Z" },
		} }
		assert(measuredAt(snap, true) == epoch("2026-01-01T00:00:20Z"), "got " .. measuredAt(snap, true))
		assert(measuredAt(snap) == epoch("2026-01-01T00:05:00Z"), "the newest reading of any: " .. measuredAt(snap))
		table.remove(snap.providers, 3)
		assert(measuredAt(snap, true) == 0, "a provider without a reading counts as 0")
	end)

	check("migrateProviders: the saved enabled list becomes the disabled list, once", function()
		fresh("d1")
		fake.kv.settings = { providers = { "claude", "codex" }, usage = true }
		store:migrateProviders()
		local s = fake.kv.settings
		assert(s.providers == nil and s.usage == true, tern.json.encode(s))
		assert(tern.json.encode(s.disabledProviders) == tern.json.encode({ "zai", "opencodego", "openrouter", "kilo", "typesafe" }),
			tern.json.encode(s.disabledProviders))
		s.disabledProviders = { "kilo" }
		store:migrateProviders()
		assert(fake.kv.settings.disabledProviders[1] == "kilo" and #fake.kv.settings.disabledProviders == 1, "migrated twice")
		fake.kv.settings = nil
		store:migrateProviders()
		assert(tern.json.encode(fake.kv.settings.disabledProviders) == tern.json.encode({ "typesafe" }), "nothing saved keeps TypeSafe off")
	end)

	check("sidebar preferences survive refresh and reset without exposing hidden recaps", function()
		fresh()
		local s = prefs.new(fakeBlock().cx, "sidebar")
		fake.kv.waitingPanes = { w = { at = os.clock(), sidebar = true } }
		scan({ { host = "tern", ternPane = 1, state = "idle", sessionId = "a", recap = "Review notes" } })
		for _, id in { "sidebarColors", "sidebarTransparent", "sidebarRecaps" } do
			assert(saveSetting(s, SETTINGS_BY_ID[id], false))
		end
		tick()
		local summary = fake.kv.summary
		assert(summary.sidebarColors == false and summary.sidebarTransparent == false and not fake.kv.sidebarRows[1].summary)
		assert(saveSetting(s, SETTINGS_BY_ID.sidebarTransparent, nil))
		assert(fake.kv.summary.sidebarTransparent and not fake.kv.summary.sidebarColors)
		assert(saveSetting(s, SETTINGS_BY_ID.sidebarRecaps, tern.json.null))
		tick()
		assert(fake.kv.sidebarRows[1].summary == "Review notes")
	end)

	check("prefs: provider rows follow detected; toggling writes disabledProviders", function()
		fresh("d1")
		local s = prefs.new(fakeBlock().cx, "providers")
		local function rowIds(): { string }
			local ids = {}
			local _, rows = settingsSections(s)
			for _, row in rows do
				table.insert(ids, row.id)
			end
			return ids
		end
		assert(#rowIds() == 0, "no rows before detection: " .. table.concat(rowIds(), ","))
		detect({ "claude", "codex", "github-copilot" })
		assert(table.concat(rowIds(), ",") == "provider.claude,provider.codex,provider.github-copilot", table.concat(rowIds(), ","))
		local copilot = SETTINGS_BY_ID["provider.github-copilot"]
		assert(copilot.label == "GitHub Copilot" and rowValue(copilot) == true, "a new provider starts on")
		assert(saveSetting(s, copilot, false))
		assert(tern.json.encode(fake.kv.settings.disabledProviders) == tern.json.encode({ "github-copilot" }), tern.json.encode(fake.kv.settings))
		assert(table.concat(store:providers(), ",") == "claude,codex", "enabled = detected - disabled")
		detect({ "claude", "github-copilot" })
		assert(table.concat(rowIds(), ",") == "provider.claude,provider.github-copilot", "a vanished provider's row goes")
		assert(SETTINGS_BY_ID["provider.codex"] == nil)
		detect({})
	end)

	check("fetchUsage: runs before detection, excludes the disabled providers", function()
		fresh("d1")
		fake.kv.settings = { disabledProviders = { "kilo", "zai" } }
		fetchUsage()
		local runs = fetchRuns()
		assert(#runs == 1, "the first fetch runs while detection is unknown")
		local argv = runs[1].argv
		local i = table.find(argv, "--exclude-providers")
		assert(i and argv[i + 1] == "kilo,zai" and not fake.has(argv, "--providers"), table.concat(argv, " "))
		fake.answer(runs[1], { stdout = fake.json({ providers = {}, detected = { { id = "zai", name = "z.ai" }, { id = "kilo", name = "Kilo" } } }) })
		fetchUsage(true)
		runs = fetchRuns()
		assert(#runs == 2, "every detected provider off still fetches, so detection keeps updating")
		argv = runs[2].argv
		i = table.find(argv, "--exclude-providers")
		assert(i and argv[i + 1] == "kilo,zai" and fake.has(argv, "--min-interval"), table.concat(argv, " "))
		fake.answer(runs[2], { stdout = fake.json({ providers = {}, detected = { { id = "zai", name = "z.ai" }, { id = "kilo", name = "Kilo" } } }) })
		readUsageCache()
		local reads = fake.runsOf("sterna_fetch.py")
		local read = reads[#reads]
		assert(fake.has(read.argv, "--cache-only"), "the cache read still runs, so detection keeps updating")
		fake.answer(read, { stdout = fake.json({ providers = {}, detected = {
			{ id = "zai", name = "z.ai" }, { id = "kilo", name = "Kilo" }, { id = "github-copilot", name = "GitHub Copilot" } } }) })
		assert(SETTINGS_BY_ID["provider.github-copilot"] and table.concat(store:providers(), ",") == "github-copilot",
			"a newly logged-in provider appears")
		detect({})
	end)

	check("ompUsage: switched during a fetch, the old answer is dropped and a new fetch follows", function()
		fresh("d1")
		fake.kv.settings = { disabledProviders = {} }
		fetchUsage()
		local s = prefs.new(fakeBlock().cx, "general")
		assert(saveSetting(s, SETTINGS_BY_ID.ompUsage, false))
		local runs = fetchRuns()
		assert(#runs == 1, "no second fetch while one runs")
		local err = fake.answer(runs[1], { stdout = fake.json({ providers = { { id = "claude", ok = true } } }) })
		assert(err == nil, err)
		assert(store.usage == nil, "the old source's answer was kept")
		runs = fetchRuns()
		assert(#runs == 2, "the queued fetch did not start")
		local i = table.find(runs[2].argv, "--usage-source")
		assert(i and runs[2].argv[i + 1] == "codexbar", table.concat(runs[2].argv, " "))
	end)

	check("readUsageCache: a read spawned before a fetch and answering after it keeps the fetch's roster", function()
		fresh("d1")
		fake.kv.settings = { disabledProviders = {} }
		readUsageCache()
		local read = fake.runsOf("sterna_fetch.py")[1]
		fetchUsage()
		local fetch = fetchRuns()[1]
		assert(fake.answer(fetch, { stdout = fake.json({ providers = {}, detected = {
			{ id = "claude", name = "Claude" }, { id = "zai", name = "z.ai" } } }) }) == nil)
		assert(fake.answer(read, { stdout = fake.json({ providers = {}, detected = { { id = "claude", name = "Claude" } } }) }) == nil)
		assert(SETTINGS_BY_ID["provider.zai"] and table.concat(store:providers(), ",") == "claude,zai",
			"the older read's roster replaced the fetch's")
		detect({})
	end)

	check("disabledProviders: changed during a fetch, a fetch of the new selection follows it", function()
		fresh("d1")
		fake.kv.settings = { disabledProviders = {} }
		detect({ "claude", "zai" })
		fetchUsage()
		local s = prefs.new(fakeBlock().cx, "providers")
		assert(saveSetting(s, SETTINGS_BY_ID["provider.zai"], false))
		assert(#fetchRuns() == 1, "no second fetch while one runs")
		assert(fake.answer(fetchRuns()[1], { stdout = fake.json({ providers = { { id = "claude", ok = true } } }) }) == nil)
		local runs = fetchRuns()
		assert(#runs == 2, "the queued fetch did not start")
		local i = table.find(runs[2].argv, "--exclude-providers")
		assert(i and runs[2].argv[i + 1] == "zai" and fake.has(runs[2].argv, "--min-interval"), table.concat(runs[2].argv, " "))
		detect({})
	end)

	check("disabledProviders: resetting an enabled provider with nothing saved changes nothing", function()
		fresh("d1")
		fake.kv.settings = nil
		detect({ "claude" })
		local generation = store.usageGeneration
		local s = prefs.new(fakeBlock().cx, "providers")
		assert(saveSetting(s, SETTINGS_BY_ID["provider.claude"], tern.json.null))
		assert(store.usageGeneration == generation, "an unchanged selection dropped the usage helpers' answers")
		detect({})
	end)

	check("scanAgents: runs after a dashboard closes, while the pane list still names it", function()
		fresh("d1")
		local b = fakeBlock()
		b.tab = "agents"
		function b.cx.render()
			error("plugin pane instance was unmounted")
		end
		blocks[99] = b
		fake.panes = { { pane = 99 } }
		local unmount = fake.blocks.dashboard.unmount
		if unmount then
			unmount(b, b.cx)
		end
		local ok, err = pcall(scanAgents)
		blocks[99] = nil
		assert(ok, err)
		assert(#fake.runsOf("sterna_agents.py") == 1, "no sweep")
	end)

	check("waitingTick: the next tick is due even when applying the answer fails", function()
		fresh("d1")
		store.waitingAt, store.waitingAtMono, store.waitingSig = 0, 0, ""
		fake.failKv.waitingView = true
		waitingTick()
		local runs = fake.runsOf("sterna_waiting.py")
		assert(#runs == 1, "ticks " .. #runs)
		local err = fake.answer(runs[1], { stdout = fake.json({ view = view({}), actions = {}, next_tick_s = 45 }) })
		assert(err == nil, "the callback raised: " .. tostring(err))
		assert(store.waitingAt >= os.time() + 40 and store.waitingAtMono >= os.clock() + 40, "next tick not scheduled")
		assert(not store.waitingTicking, "still ticking")
	end)

	check("waitingTick: a skipped tick publishes what acts on this daemon's panes", function()
		fresh("d1")
		store.waitingAt, store.waitingAtMono, store.waitingSig, store.waitingActionsSig = 0, 0, "", nil
		waitingTick()
		local runs = fake.runsOf("sterna_waiting.py")
		local answer = {
			view = view({}), skipped = "another Tern daemon ticks this state", next_tick_s = 300,
			actions = { { id = "a1", type = "park", pane = 4 } },
		}
		assert(fake.answer(runs[1], { stdout = fake.json(answer) }) == nil)
		local published = fake.kv.waitingActions
		assert(type(published) == "table" and #published == 1 and published[1].id == "a1", tern.json.encode(published))
	end)

	check("tick: while skipped, an action on this daemon's pane missing from the outbox takes a tick", function()
		local function polled(published: { any }): number
			fresh("d1", "another Tern daemon ticks this state")
			store.waitingActions, store.waitingRaw, ticks = published, "1", 3
			store.waitingAt, store.waitingAtMono = math.huge, math.huge -- no timed tick due
			fake.files[STATE_DIR .. "/waiting.stamp"] = "2"
			fake.files[WAITING_FILE] = fake.json({ actions = {
				{ id = "a1", type = "park", pane = 4, daemon = "d1" },
				{ id = "a2", type = "park", pane = 4, daemon = "d2" },
				{ id = "a3", type = "toast" },
			} })
			tick()
			local runs = 0
			for _, r in fake.runsOf("sterna_waiting.py") do
				runs += if fake.has(r.argv, "tick") then 1 else 0
			end
			return runs
		end
		assert(polled({}) == 1, "a1 queued since the outbox went out")
		assert(polled({ { id = "a1" } }) == 0, "the outbox is current")
		assert(polled({ { id = "a1" }, { id = "a0" } }) == 1, "a0 gone since the outbox went out")
	end)

	check("applyUsage: a failure without stderr still says something", function()
		fresh("d1")
		applyUsage({ status = 2, stdout = "", stderr = "", timed_out = false })
		assert(store.usageError == "exit 2", "got " .. tostring(store.usageError))
		applyUsage({ status = 0, stdout = "not json", stderr = "", timed_out = false })
		assert(store.usageError == "unreadable answer", "got " .. tostring(store.usageError))
		applyUsage({ status = 1, stdout = "", stderr = "boom\nmore", timed_out = false })
		assert(store.usageError == "boom", "got " .. tostring(store.usageError))
	end)

	check("waitingPeek: the selected row lists what is on you, with the start of the agent's reply", function()
		fresh("d1")
		local reply = "Fixed the nit. " .. string.rep("q", 900)
		local r = { session = "s1", note = "retry", waits = {}, on_you = {
			{ id = "w1", mark = "! ", label = "PR 42 review", text = "approved by alice", report = reply },
			{ id = "w2", mark = "! ", label = "nightly job", text = "exited 0" },
		} }
		local shown = fake.text(waitingPeek(fakeBlock(), r, 0))
		for _, want in { "On you", "approved by alice", "nightly job", "exited 0", "Fixed the nit." } do
			assert(shown:find(want, 1, true), want .. " missing from:\n" .. shown)
		end
		assert(not shown:find(string.rep("q", 900), 1, true), "the reply is shown whole")
		r.on_you = {}
		assert(not fake.text(waitingPeek(fakeBlock(), r, 0)):find("On you", 1, true), "an empty On you block")
	end)

	check("prefs: the About page lists companions once the helper answers, read again on each open", function()
		fresh("d1")
		store.companionsLoading = false
		local s = prefs.new(fakeBlock().cx, "about")
		prefs.new(fakeBlock().cx, "about")
		local runs = fake.runsOf("sterna_companions.py")
		assert(#runs == 1, "a second open while one runs starts no other: " .. #runs)
		local answer = { companions = {
			{ id = "tern-awui", name = "tern-awui", url = "https://example.com/awui#install", benefit = "On the phone.",
				installed = true, status = "Installed" },
			{ id = "omp-compact", name = "omp-compact", url = "https://example.com/compact#install", benefit = "Folds tools.",
				installed = false, status = "Not found" },
			{ id = "bad", name = "bad", url = "file:///etc/passwd", benefit = "", installed = false, status = "" },
		} }
		assert(fake.answer(runs[1], { stdout = fake.json(answer) }) == nil)
		local sections = settingsSections(s)
		local section = sections[#sections]
		assert(section.title == "Works well with" and #section.rows == 2, tern.json.encode(section))
		local awui, compact = section.rows[1], section.rows[2]
		assert(awui.hint == "Installed. On the phone." and awui.control.label == "Open GitHub", tern.json.encode(awui))
		assert(compact.hint == "Not found. Folds tools." and compact.control.label == "Install steps", tern.json.encode(compact))
		prefs.event(s, { ev = "action", act = "page", value = "about" })
		runs = fake.runsOf("sterna_companions.py")
		assert(#runs == 2, "switching to About reads the status again")
		answer.companions[2].installed, answer.companions[2].status = true, "Installed"
		assert(fake.answer(runs[2], { stdout = fake.json(answer) }) == nil)
		sections = settingsSections(s)
		assert(#sections[#sections].rows == 2 and sections[#sections].rows[2].control.label == "Open GitHub", "rows updated in place")
		prefs.event(s, { ev = "action", act = "open_github", value = "companion.omp-compact" })
		local opened = fake.runsOf("https://example.com/compact#install")
		assert(#opened == 1 and opened[1].argv[1] == "xdg-open", "opens the install link")
	end)

	check("prefs: the update check fills About › Version and Update runs the helper, then reloads", function()
		fresh("d1")
		store.update, store.updateError, store.updateLoading, store.updateApplying, store.version = nil, nil, false, false, nil
		fake.files["/plugin/tern/plugin.toml"] = 'id = "sterna"\nversion = "1.0.0"\n'
		local cx = fakeBlock().cx
		local copied = {}
		function cx.copy(_self, text: string)
			table.insert(copied, text)
		end
		local s = prefs.new(cx, "about")
		prefs.updateRows()
		local function versionRows(): { any }
			return settingsSections(s)[1].rows
		end
		assert(prefs.newerRelease() == nil, "nothing known yet")
		local rows = versionRows()
		assert(#rows == 1 and rows[1].label == "Sterna 1.0.0" and rows[1].control == nil, tern.json.encode(rows))
		prefs.checkUpdate()
		prefs.checkUpdate()
		local runs = fake.runsOf("sterna_update.py")
		assert(#runs == 1 and fake.has(runs[1].argv, "check"), "one check at a time")
		local answer = {
			current = "1.0.0", latest = "1.1.0", newer = true, url = "https://github.com/materemias/sterna/releases/tag/v1.1.0",
			update = { possible = false, reason = "Branch master has commits v1.1.0 doesn't.", command = "git -C /x merge v1.1.0" },
			components = {
				{ id = "tern", name = "Tern plugin", current = "1.0.0", outdated = true, status = "1.1.0 is available.", steps = "", command = "", url = "https://github.com/materemias/sterna" },
				{ id = "plasma", name = "Plasma widget", current = "1.0.0", latest = "1.1.0", outdated = true, status = "1.1.0 is available.",
					steps = "Rebuild the widget.", command = "cmake --build /b", url = "https://github.com/materemias/sterna/releases/tag/v1.1.0" },
				{ id = "omp", name = "omp extension", current = "1.0.0", outdated = false, status = "Up to date.", steps = "", command = "",
					url = "https://github.com/materemias/sterna#omp" },
			},
		}
		assert(fake.answer(runs[1], { stdout = fake.json(answer) }) == nil)
		assert(prefs.newerRelease() == "1.1.0", "the footer's segment shows")
		rows = versionRows()
		assert(#rows == 3 and rows[1].hint == "1.1.0 is available.", tern.json.encode(rows))
		assert(rows[2].label == "Update to 1.1.0" and rows[2].control.label == "Copy command", tern.json.encode(rows[2]))
		assert(rows[3].control.label == "Open GitHub", tern.json.encode(rows[3]))
		-- Refused: activation copies the command and runs nothing.
		prefs.event(s, { ev = "action", act = "open_github", value = "update.apply" })
		assert(copied[1] == "git -C /x merge v1.1.0" and #fake.runsOf("sterna_update.py") == 1, tern.json.encode(copied))
		-- Updates: every other part, its command to copy and its link; the Tern plugin is the Version rows.
		local updates = settingsSections(s)[2]
		assert(updates.title == "Updates" and #updates.rows == 3, tern.json.encode(updates))
		assert(updates.rows[1].label == "Plasma widget 1.0.0" and updates.rows[1].hint == "1.1.0 is available. Rebuild the widget."
			and updates.rows[1].control.label == "Copy command", tern.json.encode(updates.rows[1]))
		assert(updates.rows[2].control.label == "Open GitHub" and updates.rows[3].label == "omp extension 1.0.0"
			and updates.rows[3].control.label == "Open GitHub", tern.json.encode(updates.rows))
		prefs.event(s, { ev = "action", act = "open_github", value = "component.plasma" })
		assert(copied[2] == "cmake --build /b", tern.json.encode(copied))
		prefs.event(s, { ev = "action", act = "open_github", value = "component.omp" })
		assert(#fake.runsOf("https://github.com/materemias/sterna#omp") == 1, "opens the part's link")
		-- Without a newer release, an outdated part still raises the footer's segment, opening on its row.
		store.update.newer = false
		prefs.updateRows()
		assert(prefs.outdatedRow() == "component.plasma" and prefs.updateFocus() == "component.plasma", prefs.updateFocus())
		store.update.newer = true
		-- Possible: `update --apply`, a toast, then a reload unless Tern's own came first.
		store.update.update = { possible = true, command = "git -C /x merge --ff-only v1.1.0" }
		prefs.updateRows()
		assert(versionRows()[2].control.label == "Update", "the button updates")
		assert(prefs.updateFocus() == "update.apply", "the footer opens on Update")
		prefs.event(s, { ev = "action", act = "open_github", value = "update.apply" })
		prefs.event(s, { ev = "action", act = "open_github", value = "update.apply" })
		runs = fake.runsOf("sterna_update.py")
		assert(#runs == 2 and fake.has(runs[2].argv, "--apply"), "one apply at a time")
		local timers = {}
		local timer = tern.timer
		tern.timer = function(ms: number, fn: any)
			table.insert(timers, { ms = ms, fn = fn })
		end
		local err = fake.answer(runs[2], { stdout = fake.json({ ok = true, updated = true, from = "1.0.0", to = "1.1.0" }) })
		tern.timer = timer
		assert(err == nil, err)
		local toast = cx.toasts[#cx.toasts]
		assert(toast[1] == "success" and toast[2] == "Updated to 1.1.0", tern.json.encode(cx.toasts))
		local function reloads(): number
			local n = 0
			for _, r in fake.runsOf("sterna_update.py") do
				n += if fake.has(r.argv, "reload") then 1 else 0
			end
			return n
		end
		runs = fake.runsOf("sterna_update.py")
		assert(#runs == 3 and fake.has(runs[3].argv, "check"), "the rows check the updated checkout")
		assert(#timers == 1 and reloads() == 0, "the reload waits for Tern's own")
		timers[1].fn()
		assert(reloads() == 1, "reloads when Tern didn't")
		-- An apply that outlived its VM toasts from the new one; other children's ends don't.
		local count = #cx.toasts
		fake.handlers.process_exit({ status = 0, stdout = fake.json({ ok = true, view = {} }) }, cx)
		fake.handlers.process_exit({ status = 0, stdout = fake.json({ ok = true, updated = true, from = "1.0.0", to = "1.1.0" }) }, cx)
		assert(#cx.toasts == count + 1 and cx.toasts[#cx.toasts][2] == "Updated to 1.1.0", tern.json.encode(cx.toasts))
		-- Off: no check, the answer is forgotten and the helper's caches go, for omp too.
		saveSetting(s, SETTINGS_BY_ID.updateCheck, false)
		runs = fake.runsOf("sterna_update.py")
		assert(fake.has(runs[#runs].argv, "forget"), "the caches are forgotten")
		assert(prefs.newerRelease() == nil and prefs.outdatedRow() == nil and versionRows()[1].hint == "The update check is off: General › Updates.", tern.json.encode(versionRows()))
		store.updateLoading = false
		prefs.checkUpdate()
		assert(#fake.runsOf("sterna_update.py") == #runs, "off runs no check")
		store.writeSetting("updateCheck", nil)
	end)

	check("askLabels: only while an Agents list is open, idle omp rows once per turn, drawn after the title", function()
		fresh()
		store.labels, store.labelsAsked, store.labelsBusy, store.labelsOff = {}, {}, false, false
		local nowMs = os.time() * 1000
		store.agents = { agents = {
			{ provider = "omp", sessionId = "s1", state = "idle", host = "tern", cwd = "/w", stateChangedAt = nowMs, windowTitle = "One" },
			{ provider = "omp", sessionId = "s2", state = "working", host = "tern", cwd = "/w", stateChangedAt = nowMs },
			{ provider = "claude", sessionId = "s3", state = "idle", host = "tern", cwd = "/w", stateChangedAt = nowMs },
		} }
		local function labelRuns(): { any }
			local out = {}
			for _, r in fake.runsOf("sterna_waiting.py") do
				if fake.has(r.argv, "labels") then
					table.insert(out, r)
				end
			end
			return out
		end
		table.clear(blocks)
		store.askLabels()
		assert(#labelRuns() == 0, "asked with no list open")
		local b = fakeBlock()
		b.tab, b.filter = "agents", ""
		blocks[7] = b
		store.askLabels()
		local runs = labelRuns()
		assert(#runs == 1 and fake.has(runs[1].argv, "s1") and not fake.has(runs[1].argv, "s2") and not fake.has(runs[1].argv, "s3"),
			"asked for: " .. tern.json.encode(runs[1] and runs[1].argv))
		local err = fake.answer(runs[1], { stdout = fake.json({ ok = true, enabled = true, labels = { s1 = { "your call" } }, errors = {} }) })
		assert(err == nil, err)
		store.askLabels()
		assert(#labelRuns() == 1, "asked again for the same turn")
		local row = fake.text(agentItem(b, store.agents.agents[1], false, nowMs, ""))
		assert(string.find(row, "your call", 1, true), "row: " .. row)
		store.agents.agents[1].stateChangedAt = nowMs + 1
		row = fake.text(agentItem(b, store.agents.agents[1], false, nowMs, ""))
		assert(not string.find(row, "your call", 1, true), "an older turn's label: " .. row)
		store.askLabels()
		assert(#labelRuns() == 2, "a new turn is not asked")
		runs = labelRuns()
		err = fake.answer(runs[2], { stdout = fake.json({ ok = true, enabled = true, labels = {}, errors = { s1 = "Jev failed: 429" } }) })
		assert(err == nil, err)
		row = fake.text(agentItem(b, store.agents.agents[1], false, nowMs, ""))
		assert(not string.find(row, "your call", 1, true), "a failed turn shows the older label: " .. row)
		blocks[7] = nil
		store.agents = nil
	end)

end)() end
