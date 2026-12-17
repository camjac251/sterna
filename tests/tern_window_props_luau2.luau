-- Each generated example gets a fresh window, kv, clocks and action state.
do (function()
	local realOs = os
	local wall, mono = 2000000000, 100000
	local function rng(seed)
		local state = seed
		return function(lo, hi)
			state = state * 48271 % 2147483647
			return lo + state % (hi - lo + 1)
		end
	end
	local function fresh()
		fake.reset()
		fake.frozenKv = true
		opened = nil
		table.clear(restoreWaiters)
		table.clear(cardLive)
		table.clear(seenAsked)
		table.clear(acted)
		table.clear(heldSince)
		lastWaitingRequest, summarySig = nil, ""
	end
	local function prop(name, fn)
		check("luau2 window: " .. name, function()
			for seed = 1, 40 do
				wall, mono = 2000000000 + seed * 10000, 100000 + seed * 100
				os = setmetatable({ time = function() return wall end, clock = function() return mono end }, { __index = realOs })
				local chrome = tern.chrome
				local ok, err = pcall(function() fresh(); fn(rng(seed), seed) end)
				tern.chrome = chrome
				os = realOs
				assert(ok, "seed=" .. seed .. ": " .. tostring(err))
			end
		end)
	end
	local function context(panes, kind)
		local cx = { panes = panes or {}, cards = {}, draws = {}, closed = {}, focused = {}, unparked = {}, moved = {}, toasts = {}, commands = {}, creates = {}, refreshes = 0 }
		cx.session = {
			panes = function() return cx.panes end,
			tabs = function() return { { id = 1 } } end,
			sessions = function() return {} end,
			focused = function() return cx.current or (cx.panes[1] and cx.panes[1].pane) end,
			layout = function() return { root = cx.tree } end,
		}
		cx.hosts = { current = function() return { kind = kind or "local", id = if kind == "remote" then 1 else 0 } end }
		cx.agents = { transcript = function() return {} end }
		cx.layout = {
			snapshot = function() return { marker = "original-layout" } end,
			close = function(_, pane)
				table.insert(cx.closed, pane)
				for i = #cx.cards, 1, -1 do if cx.cards[i].pane == pane then table.remove(cx.cards, i) end end
			end,
			focus = function(_, pane) table.insert(cx.focused, pane); return true end,
			unpark = function(_, pane)
				table.insert(cx.unparked, pane)
				for _, p in cx.panes do if p.pane == pane then p.parked = false end end
				return true
			end,
			move_to_new_tab = function(_, pane) table.insert(cx.moved, pane); return 42 end,
			float = function() return true end,
			color_tab = function() end,
			park = function() return true end,
			move = function(_, pane, target, direction)
				table.insert(cx.moved, { pane = pane, target = target, direction = direction })
				cx.tree = { split = "right", { pane = target }, { pane = pane } }
				return true
			end,
		}
		cx.canvas = {
			list = function() return cx.cards end,
			set = function(_, pane, value) table.insert(cx.draws, { pane = pane, value = value }) end,
			open = function(_, value)
				local pane = 2000 + #cx.cards
				table.insert(cx.cards, { pane = pane, owner = "sterna", about = value.about })
				table.insert(cx.draws, { pane = pane, value = value })
				return pane
			end,
		}
		function cx.window_key() return "local-window" end
		function cx.toast(_, ...) table.insert(cx.toasts, { ... }) end
		function cx.action(_, name) table.insert(cx.commands, name) end
		function cx.new_block(_, name, args, where, opts)
			local pane = 2 ^ 44 + 1001
			table.insert(cx.creates, { name = name, args = args, where = where, opts = opts, pane = pane })
			table.insert(cx.panes, { pane = pane, tab = 1, block = name, focused = true })
			cx.current = pane
			local target = cx.panes[1].pane
			cx.tree = { split = "right", { pane = pane }, { pane = target } }
			return pane
		end
		return cx
	end
	local function answer(run, data, cx)
		run.cx = cx
		local err = fake.answer(run, { stdout = fake.json(data) })
		assert(err == nil, err)
	end
	local function waitingRuns(verb)
		local out = {}
		for _, run in fake.runsOf("sterna_waiting.py") do if fake.has(run.argv, verb) then table.insert(out, run) end end
		return out
	end
	local function showing(cx)
		return fake.text(cx.draws[#cx.draws].value)
	end

	prop("focus recovery unparks only parked panes and expires old requests [e526995,70f49d3,7a9ddee]", function(r, seed)
		local pane = r(1, 100000)
		for _, parked in { false, true } do
			for _, failed in { false, true } do
				fresh()
				local cx = context({ { pane = pane, tab = 1, parked = parked } })
				fake.kv.waitingRequest = { pane = 999, target = pane, op = "open", seq = seed, at = wall, error = if failed then "focus refused" else nil }
				waitingRequest(cx)
				assert(#cx.unparked == (if parked then 1 else 0), "nonparked pane unparked")
				assert(#cx.focused == (if failed and not parked then 0 else 1), "failed focus was silently retried for a visible pane")
				assert(#cx.toasts == (if failed and not parked then 1 else 0), "focus failure not reported")
				if parked then assert(cx.unparked[1] == pane and cx.moved[1] == pane, "parked pane did not receive its own tab") end
			end
		end
		fresh()
		local cx = context({ { pane = pane, tab = 1, parked = true } })
		fake.kv.waitingRequest = { pane = 999, target = pane, op = "open", seq = seed, at = wall - r(16, 200) }
		waitingRequest(cx)
		assert(#cx.unparked == 0 and #cx.focused == 0, "expired request stole focus")
	end)

	prop("unclaimed focus failure is reported only if no window takes the request [e526995,7a9ddee]", function(r, seed)
		for _, claimed in { false, true } do
			fresh()
			local cx = context({ { pane = 99, tab = 1, block = KIND } })
			local target = r(100, 100000)
			fake.kv.waitingRequest = { pane = 99, target = target, op = "open", seq = seed, at = wall, error = "unreachable-" .. seed }
			waitingRequest(cx)
			assert(#cx.toasts == 0, "cross-window request toasted immediately")
			if claimed then fake.kv.waitingRequestTaken = seed end
			for _, timer in fake.timers do if timer.delay == 2000 then timer.cb(cx) end end
			assert(#cx.toasts == (if claimed then 0 else 1), "wrong unclaimed focus notification")
			if not claimed then assert(fake.text(cx.toasts):find("unreachable-" .. seed, 1, true)) end
		end
	end)

	prop("leases expire on monotonic time and reject pre-reboot future stamps [ed214ca]", function(r)
		local cx = context()
		local left = r(1, 30)
		fake.kv.waitingLeader = { key = "other-window", expires = mono + left }
		assert(not leading(cx))
		wall -= r(100, 100000)
		assert(not leading(cx) and fake.kv.waitingLeader.key == "other-window", "wall rollback invalidated a valid lease")
		mono += left
		assert(not leading(cx), "claim acts before a competing claim can settle")
		assert(fake.kv.waitingLeader.key == "local-window" and leading(cx), "expired lease never handed over")
		fake.kv.waitingLeader = { key = "other-window", expires = mono + r(31, 1000000) }
		assert(not leading(cx) and fake.kv.waitingLeader.key == "local-window", "pre-reboot future lease blocked this window")
	end)

	prop("card refresh follows view changes and bounded local/full ages [5c3ac22,7a9ddee]", function(r, seed)
		local pane, canvas = r(1, 500), r(501, 999)
		local session = "session." .. seed .. "_" .. r(1, 999) .. "-x"
		local cx = context({ { pane = pane, tab = 1, title = "test" } })
		cx.cards = { { pane = canvas, owner = "sterna", about = CARD_ABOUT .. pane .. " for session " .. session .. ". Seen…" } }
		fake.kv.waitingView = { sessions = { { pane = pane, session_id = session, title = "first" } }, panes = {} }
		refreshCards(cx) -- take over an already open card after a VM reload
		assert(#waitingRuns("card") == 0)
		fake.kv.waitingView.sessions[1].title = "changed-" .. seed
		refreshCards(cx); refreshCards(cx)
		local reads = waitingRuns("card")
		assert(#reads == 1 and fake.has(reads[1].argv, "--cached") and fake.has(reads[1].argv, session), "view change did not request one cached read")
		answer(reads[1], { ok = true, card = { session_id = session, title = "changed-" .. seed, note = "visible-" .. seed } }, cx)
		assert(showing(cx):find("visible-" .. seed, 1, true), "changed card not redrawn")
		wall += 59; refreshCards(cx); assert(#waitingRuns("card") == 1)
		wall += 1; refreshCards(cx)
		reads = waitingRuns("card"); assert(#reads == 2 and fake.has(reads[2].argv, "--cached"))
		answer(reads[2], { ok = true, card = { session_id = session, title = "local" } }, cx)
		wall += 540; refreshCards(cx)
		reads = waitingRuns("card"); assert(#reads == 3 and not fake.has(reads[3].argv, "--cached"), "full refresh did not run at ten minutes")
		local branch = "branch-" .. r(1, 99999)
		answer(reads[3], { ok = true, card = { session_id = session, title = "full", branch = branch } }, cx)
		wall += r(60, 120); refreshCards(cx)
		reads = waitingRuns("card")
		answer(reads[4], { ok = true, card = { session_id = session, title = "cached", branch = fake.NULL } }, cx)
		assert(showing(cx):find(branch, 1, true), "cached refresh erased the full card's branch")
		assert(fake.kv.waitingPoke == nil, "read-only refresh triggered a state-mutating tick")
	end)

	prop("pane cards redraw on changed records and close when the record disappears [5c3ac22,7a9ddee]", function(r, seed)
		local pane, canvas = r(1, 500), r(501, 999)
		local cx = context({ { pane = pane, tab = 1 } })
		cx.cards = { { pane = canvas, owner = "sterna", about = CARD_ABOUT .. pane .. ". Seen…" } }
		fake.kv.waitingView = { sessions = {}, panes = { { pane = pane, title = "old" } } }
		refreshCards(cx)
		local note = "new-note-" .. seed
		fake.kv.waitingView.panes[1].note = note
		refreshCards(cx)
		assert(showing(cx):find(note, 1, true) and #waitingRuns("card") == 0, "pane card did not use the updated record")
		fake.kv.waitingView = { panes = {}, sessions = { { pane = pane, session_id = "new-session", live = true } } }
		refreshCards(cx)
		assert(cx.closed[1] == canvas, "new session in the same pane kept the vanished pane record's card")
	end)

	prop("JSON null is absence in card titles, banners, waits and PRs [7a9ddee]", function(r, seed)
		local pane = r(1, 99999)
		local cx = context({ { pane = pane, tab = 1, title = "pane-title-" .. seed } })
		local title = cardTitle(cx, pane, { title = fake.NULL, label = fake.NULL })
		assert(title == "pane-title-" .. seed, "null suppressed the pane title fallback")
		local label = "label-" .. r(1, 99999)
		local w = waitRow({ kind = "time", state = "waiting", summary = fake.NULL, label = label, mark = fake.NULL }, wall, false)
		assert(fake.text(w):find(label, 1, true) and not fake.text(w):find("null", 1, true), "null summary or mark leaked")
		local pr = prRow({ number = r(1, 9999), title = fake.NULL, repo = label, url = fake.NULL })
		assert(fake.text(pr):find(label, 1, true) and not fake.text(pr):find("null", 1, true), "null PR title suppressed repo fallback")
		local row = { outcome = "attention" }
		-- The banner reads its first outstanding wait.
		row.waits = { { state = "waiting", outcome = "attention", reason = fake.NULL, label = label } }
		local banner = cardBanner(row, wall)
		assert(fake.text(banner):find(label, 1, true) and not fake.text(banner):find("null", 1, true), "null reason hid the attention label")
	end)

	prop("failed action acknowledgements back off without replaying the effect [7a9ddee,ed214ca]", function(r, seed)
		local pane, attempts = r(1, 99999), 0
		local cx = context({ { pane = pane, tab = 1, parked = false } })
		local errText = "-layout-error " .. seed
		cx.layout.park = function() attempts += 1; return false, errText end
		fake.kv.waitingActions = tern.json.array({ { id = "a-" .. seed, type = "park", pane = pane } })
		runActions(cx, true)
		for i = 1, r(5, 8) do
			local sent = waitingRuns("ack")
			assert(#sent == i and attempts == 1, "ack retry replayed the pane effect")
			assert(fake.has(sent[i].argv, "--error=" .. errText), "option-like error corrupted CLI arguments")
			assert(fake.answer(sent[i], { status = 1, stderr = "retry me" }) == nil)
			local delay = math.min(60, 5 * 2 ^ (i - 1))
			wall -= r(100, 100000)
			mono += delay - 1
			runActions(cx, true); assert(#waitingRuns("ack") == i, "ack retried early")
			mono += 1
			runActions(cx, true); assert(#waitingRuns("ack") == i + 1, "wall rollback stalled ack")
		end
		local sent = waitingRuns("ack")
		answer(sent[#sent], { ok = true }, cx)
		local count = #sent
		mono += r(100, 10000); runActions(cx, true)
		assert(#waitingRuns("ack") == count and attempts == 1, "successful ack repeated")
		fake.kv.waitingActions = tern.json.array()
		runActions(cx, true)
		-- An action whose id is gone leaves no work to retry, even after clock jumps.
		mono += r(100, 10000); runActions(cx, true)
		assert(#waitingRuns("ack") == count)
	end)

	prop("free text including option-like prefixes stays one CLI argument [7a9ddee]", function(r, seed)
		local pane = r(1, 99999)
		local cx = context({ { pane = pane, tab = 1 } })
		local note = "--note-" .. seed .. " quoted ' \" text " .. r(1, 9999)
		local command = "-command " .. seed .. " ; printf '%s' \"x\""
		local interval = "15m"
		local prompts = { command, interval, note }
		function cx.prompt()
			return { next = function(_, done) done(table.remove(prompts, 1), nil, cx) end }
		end
		function cx.pick() return { next = function(_, done) done({ park = false }, nil, cx) end } end
		local label = "-zsh " .. seed
		SET_ASIDE_FLOWS.check(cx, { pane = pane, cwd = "/work", label = label, note = "", waitingFor = "" })
		local sent = waitingRuns("add")
		assert(#sent == 1)
		for _, expected in { "--label=" .. label, "--note=" .. note, "--argv=" .. command, "--interval=" .. interval } do
			assert(fake.has(sent[1].argv, expected), "lost CLI value: " .. expected)
		end
		fake.runs = {}
		prompts = { "--manual " .. seed }
		SET_ASIDE_FLOWS["for"](cx, { pane = pane, label = label, waitingFor = "" })
		assert(fake.has(waitingRuns("what")[1].argv, "--text=--manual " .. seed))
		local time = "-date " .. r(1, 9999)
		assert(timeArgs(time)[1] == "--at=" .. time)
		prTarget("-owner/repo#" .. seed, { pane = pane }, function(args)
			assert(args[1] == "--pr=-owner/repo#" .. seed)
		end)
		fake.runs = {}
		local repo = "-owner/repo" .. seed
		prompts = { repo, note }
		SET_ASIDE_FLOWS.release(cx, { pane = pane, cwd = "/work", label = label, note = "" })
		local gh = fake.runs[1]
		gh.cx = cx
		assert(fake.answer(gh, { stdout = "owner/repo" }) == nil)
		assert(fake.has(waitingRuns("add")[1].argv, "--repo=" .. repo), "release repo became a CLI option")
		fake.runs = {}
		cx.panes[1].block = KIND
		prompts = { "--changed-" .. seed }
		fake.kv.waitingRequest = { pane = pane, seq = seed, at = wall, op = "what", text = "--old", args = { "what", "--pane", tostring(pane) } }
		waitingRequest(cx)
		assert(fake.has(waitingRuns("what")[1].argv, "--text=--changed-" .. seed), "editing a manual wait lost option-like text")
	end)

	prop("a fired wait opens its card once until the seen publication [7a9ddee]", function(r, seed)
		local pane = r(1, 99999)
		local cx = context({ { pane = pane, tab = 1, title = "shell" } })
		fake.kv.waitingView = { sessions = {}, panes = { { pane = pane, label = "waiting" } } }
		fake.kv.summary = { waiting = { panes = { [tostring(pane)] = { unseen = true } } } }
		fake.handlers.focus({ pane = pane }, cx)
		assert(#cx.cards == 1, "first focus did not open a card")
		local canvas = cx.cards[1].pane
		cx.layout:close(canvas)
		wall += r(11, 100)
		fake.handlers.focus({ pane = pane }, cx)
		assert(#cx.cards == 0, "refocus reopened the same unseen firing")
		fake.kv.summary.waiting.panes[tostring(pane)].unseen = false
		poll(nil)
		fake.kv.summary.waiting.panes[tostring(pane)].unseen = true
		fake.handlers.focus({ pane = pane }, cx)
		assert(#cx.cards == 1, "next firing did not open a new card")
	end)

	prop("remote dashboard layout uses its window and full pane identity [2593d4e]", function(r)
		local target = 2 ^ 44 + r(1, 999)
		local cx = context({ { pane = target, tab = 1, title = "remote shell" } }, "remote")
		toggle(cx, "agents")
		assert(#cx.creates == 1 and cx.creates[1].name == KIND and cx.creates[1].args[1] == "agents", "remote window opened no dashboard")
		local popup = cx.creates[1].pane
		for i = 1, 4 do
			local timer = fake.timers[i]
			if timer then timer.cb(cx) end
		end
		assert(#cx.moved == 1 and cx.moved[1].pane == popup and cx.moved[1].target == target, "dashboard moved on the wrong host or pane")
		assert(cx.commands[1] == "equalize" and #fake.runs == 0, "remote layout used local CLI processes")
		-- A pane with the same low bits must not be mistaken for this remote dashboard.
		assert(paneInfo(cx, target % (2 ^ 44)) == nil, "remote high bits discarded")
	end)

	prop("poll refreshes visible summary changes, not identical republications [5bdb361]", function(r)
		local count, expected = 0, 0
		tern.chrome = { refresh = function() count += 1 end }
		local previous = ""
		for _ = 1, r(5, 20) do
			local value = r(0, 3)
			fake.kv.summary = { counts = { idle = value } }
			local sig = tostring(value)
			if sig ~= previous then expected += 1 end
			poll(nil)
			assert(count == expected, "summary change did not refresh the chrome exactly once")
			previous = sig
		end
	end)

	prop("rename adoption migrates only former widgets and closes only former dashboards [3ad7397]", function(r, seed)
		local widgets, expected, panes, closing = {}, {}, {}, {}
		local prefixes = { "codexbar-agentview/", "sterna/", "other/", "codexbar-agentviewer/" }
		local kinds = { "codexbar-agentview.dashboard", KIND, CANVAS_KIND, "terminal" }
		for i = 1, r(8, 24) do
			local prefix = prefixes[if i <= 4 then i else r(1, #prefixes)]
			local suffix = "widget-" .. seed .. "-" .. i .. "/sub-" .. r(1, 999)
			local size = r(1, 20)
			table.insert(widgets, { id = prefix .. suffix, size = size, options = { keep = seed + i } })
			table.insert(expected, { id = (if prefix == "codexbar-agentview/" then "sterna/" else prefix) .. suffix, size = size, options = { keep = seed + i } })
			local kind = kinds[if i <= 4 then i else r(1, #kinds)]
			local pane = seed * 1000 + i
			table.insert(panes, { pane = pane, tab = 1, block = kind })
			if kind == "codexbar-agentview.dashboard" then table.insert(closing, pane) end
		end
		local cx, writes = context(panes), 0
		cx.settings = {
			get = function(_, key) assert(key == "widgets"); return widgets end,
			set = function(_, key, value)
				assert(key == "widgets")
				writes += 1
				widgets = value
			end,
		}
		adoptFormerId(cx)
		assert(tern.json.encode(widgets) == tern.json.encode(expected), "rename lost widget identity, order or options")
		assert(tern.json.encode(cx.closed) == tern.json.encode(closing), "rename closed a current/other pane or retained a former dashboard")
		assert(writes == 1, "migrated widgets were not persisted")
		cx.panes = {}
		adoptFormerId(cx)
		assert(writes == 1, "already migrated widgets were needlessly rewritten")
	end)
end)() end
