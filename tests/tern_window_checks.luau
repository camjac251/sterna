-- Checks of tern/window.luau, appended to it by tests/test_tern_luau.py after
-- tests/tern_fake.luau: they see its top-level locals. Inside a function, to
-- add no local to its main chunk.

do (function()
	fake.frozenKv = true

	-- A window on `kind` ("local" or "remote") showing `panes` in `tabs`.
	local function fakeCx(key: string, kind: string, panes: { any }, tabs: { any }?): any
		local cx = { toasts = {} :: { string }, colored = {} :: { any }, parkedPanes = {} :: { number } }
		function cx.window_key()
			return key
		end
		cx.session = {
			panes = function()
				return panes
			end,
			tabs = function()
				return tabs or {}
			end,
			sessions = function()
				return {}
			end,
		}
		cx.hosts = {
			current = function()
				return { id = if kind == "local" then 0 else 1, name = kind, kind = kind, current = true, sessions = {}, panes = {} }
			end,
		}
		cx.layout = {
			color_tab = function(_, id: number, color: string?)
				table.insert(cx.colored, { id = id, color = color })
			end,
			park = function(_, pane: number)
				table.insert(cx.parkedPanes, pane)
				return true
			end,
		}
		function cx.toast(_, _level: string, text: string)
			table.insert(cx.toasts, text)
		end
		return cx
	end

	local function fresh()
		fake.reset()
		table.clear(acted)
		table.clear(heldSince)
	end

	check("sidebar groups interleaved checkouts, preserving attention and pane identity", function()
		fresh()
		local cx = fakeCx("w", "local", { { pane = 9 }, { pane = 2 }, { pane = 3, parked = true }, { pane = 4 } })
		fake.kv.sidebarRows = {
			{ pane = 9, folder = "app", cwd = "/one/app", state = "working", interacted = 30000 },
			{ pane = 2, folder = "lib", cwd = "/one/lib", state = "idle" },
			{ pane = 3, folder = "app", cwd = "/one/app", state = "idle" },
			{ pane = 4, folder = "app", cwd = "/two/app", state = "working" },
			{ pane = 8, folder = "remote" },
		}
		local s = { waiting = { panes = { ["2"] = { on_me = true } } } }
		local rows = railAgents(cx, s, 150)
		assert(#rows == 4 and rows[1].pane == 9 and rows[1].age == "2m" and rows[2].pane == 3)
		assert(rows[1].project == rows[2].project and rows[2].state == "parked")
		assert(rows[3].project == "lib" and rows[3].onMe and not rows[4].onMe)
		assert(rows[4].project ~= rows[1].project and rows[4].pane == 4)
		assert(#railAgents(fakeCx("r", "remote", { { pane = 9 } }), s, 150) == 0)
	end)

	check("focus switches the sidebar before a timer or a stale card can reply", function()
		fresh()
		local cx = fakeCx("w", "local", { { pane = 1, title = "First" }, { pane = 2, title = "Second" } })
		local focused = 1
		function cx.session.focused() return focused end
		fake.kv.paneSessions = { ["1"] = { provider = "omp", session = "a" }, ["2"] = { provider = "omp", session = "b" } }
		fake.mounts.rail = {}
		rail = {}
		refreshRail(cx)
		local first = rail
		focused = 2
		fake.handlers.focus({ pane = 2 }, cx)
		local shown = fake.mounts.rail.model
		assert(shown.pane == 2 and shown.title == "Second" and not shown.refresh)
		drawRail(cx, first)
		assert(fake.mounts.rail.model.pane == 2 and shown.title == "Second")
		rail = nil
	end)

	check("a new session gains its first recap without a focus change", function()
		fresh()
		local cx = fakeCx("w", "local", { { pane = 1, title = "Live title" } })
		function cx.session.focused() return 1 end
		fake.mounts.rail = {}
		fake.kv.waitingView = { extension_panes = { ["1"] = { session = "new" } } }
		rail = {}
		local function respond(recap)
			local runs = fake.runsOf("sterna_waiting.py")
			local read = runs[#runs]
			assert(read and not read.answered, "no card read for the new session data")
			read.cx = cx
			local card = { session_id = "new", pane = 1, live = true, recap = recap }
			assert(not fake.answer(read, { stdout = fake.json({ ok = true, card = card }) }))
		end
		refreshRail(cx)
		respond(nil)
		assert(fake.mounts.rail.model.title == "Live title" and not fake.mounts.rail.model.status)
		fake.kv.paneSessions = { ["1"] = { provider = "omp", session = "new" } }
		refreshRail(cx)
		respond("First recap")
		assert(fake.mounts.rail.model.recap == "First recap")
		rail = nil
	end)

	check("a title click cannot rename the replacement omp in the same pane", function()
		fresh()
		local pane = { pane = 1, title = "First", kind = "agent" }
		local cx = fakeCx("w", "local", { pane })
		fake.kv.summary = {}
		fake.kv.sidebarRows = { { pane = 1, provider = "omp", title = "First", folder = "app" } }
		function cx.session.focused() return 1 end
		fake.mounts.rail = {}
		local function publish(pid)
			fake.kv.waitingView = { extension_panes = { ["1"] = { session = "a", rename_pid = pid } } }
		end
		rail = {}
		publish(42)
		refreshRail(cx)
		local click = { ev = "rename", key = "rename", value = fake.mounts.rail.model.version }
		publish(43)
		railEvent(click, cx)
		for _, call in fake.runsOf("sterna_waiting.py") do
			assert(not fake.has(call.argv, "rename-request"))
		end
		click.value = fake.mounts.rail.model.version
		railEvent(click, cx)
		local calls = fake.runsOf("sterna_waiting.py")
		local args = calls[#calls].argv
		assert(fake.has(args, "rename-request") and fake.has(args, "43") and fake.has(args, "a"))
		pane.title = "Regenerated title"
		refreshRail(cx)
		local shown = fake.mounts.rail.model
		assert(shown.title == pane.title and shown.agents[1].title == pane.title)
		rail = nil
	end)

	check("sidebar offers manual GitHub refresh only for PR and issue links", function()
		fresh()
		local info = { pane = 1, title = "Session" }
		local cx = fakeCx("w", "local", { info })
		local card = { links = { { url = "https://github.com/example/project" } } }
		local r = { pane = 1, session = "a", card = card }
		assert(not railModel(cx, r, info).refresh)
		card.links[1].url ..= "/issues/32"
		assert(railModel(cx, r, info).refresh)
		card.links = {}
		card.prs = { { number = 11, url = "https://github.com/example/project/pull/11" } }
		assert(railModel(cx, r, info).refresh)
	end)

	check("a failed sidebar update does not strand a dashboard on focus loss", function()
		fresh()
		local cx = fakeCx("w", "local", { { pane = 1, title = "Shell" }, { pane = 9, block = KIND } })
		function cx.session.focused() return 1 end
		local closed
		function cx.layout.close(_, id) closed = id end
		local saved = tern.ui.update
		tern.ui.update = function() error("renderer disconnected") end
		rail = {}
		fake.handlers.focus({ pane = 1 }, cx)
		rail, tern.ui.update = nil, saved
		assert(closed == 9, "dashboard still open after focusing the shell")
	end)

	check("the sidebar reopens on the side and at the sizes it was left with", function()
		fresh()
		fake.frozenKv = true
		local cx = fakeCx("w", "local", { { pane = 1, title = "Shell" } })
		function cx.session.focused() return 1 end
		railEvent({ key = "dock", ev = "dock", value = "left" }, cx)
		railEvent({ key = "width", ev = "size", value = "324" }, cx)
		railEvent({ key = "detailShare", ev = "size", value = "0.245" }, cx)
		-- Tern may draw the mount before the first update, which no longer moves the sidebar.
		local mount, layout = tern.ui.mount, nil
		tern.ui.mount = function(id, spec)
			layout = spec.model.layout
			mount(id, spec)
		end
		toggleRail(cx)
		toggleRail(cx)
		tern.ui.mount = mount
		fake.frozenKv = false
		assert(layout and layout.left == true and layout.width == 324 and layout.detailShare == 0.245, tern.json.encode(layout))
	end)

	check("an answer to a replaced Stop question runs neither action", function()
		fresh()
		local cx = fakeCx("w", "local", { { pane = 1 } })
		local ran = {}
		confirmStop(cx, "a", function() table.insert(ran, "a") end)
		local first = fake.question().event
		confirmStop(cx, "b", function() table.insert(ran, "b") end)
		first({ key = "stop", ev = "answer", value = "confirm" }, cx)
		assert(#ran == 0 and fake.question().model.what == "b", "the old alert answered for the new question")
		fake.question().event({ key = "stop", ev = "answer", value = "confirm" }, cx)
		assert(#ran == 1 and ran[1] == "b" and not fake.question())
	end)

	check("sidebar opens a parked single-pane tab even when it cannot split it out", function()
		fresh()
		local pane = { pane = 4, parked = true }
		local cx = fakeCx("w", "local", { pane })
		local focused
		function cx.layout.unpark() pane.parked = false; return true end
		function cx.layout.move_to_new_tab() return nil, "already the only block of a tab" end
		function cx.layout.focus(_, id) focused = id end
		jumpRail(cx, 4)
		assert(focused == 4 and not pane.parked and #cx.toasts == 0)
	end)

	check("lead: a window on a remote host takes up no pane action", function()
		fresh()
		fake.kv.waitingActions = tern.json.array({ { id = "p1", type = "park", pane = 5 } })
		local remote = fakeCx("w1", "remote", { { pane = 5, tab = 1, parked = false } })
		lead(remote)
		assert(#remote.parkedPanes == 0, "parked a remote pane 5")
		local here = fakeCx("w2", "local", { { pane = 5, tab = 1, parked = false } })
		lead(here)
		assert(#here.parkedPanes == 1, "the local window parks pane 5")
	end)

	check("publishPanes: a window on a remote host publishes none of its panes", function()
		fresh()
		publishPanes(fakeCx("w1", "remote", { { pane = 5, parked = true } }))
		local entry = fake.kv.waitingPanes and fake.kv.waitingPanes.w1
		assert(entry and #entry.panes == 0 and #entry.parked == 0, "published " .. tern.json.encode(entry))
		publishPanes(fakeCx("w2", "local", { { pane = 5, parked = true } }))
		entry = fake.kv.waitingPanes.w2
		assert(entry and entry.panes[1] == 5 and entry.parked[1] == 5, "local panes missing")
	end)

	check("lead: a window on a remote host neither leads nor colors tabs", function()
		fresh()
		fake.kv.summary = { waiting = { panes = { ["5"] = { on_me = true, outcome = "attention" } } } }
		local remote = fakeCx("w1", "remote", { { pane = 5, tab = 1 } }, { { id = 1 } })
		lead(remote)
		assert(fake.kv.waitingLeader == nil, "took the lease")
		assert(#remote.colored == 0, "colored a remote tab")
		local here = fakeCx("w2", "local", { { pane = 5, tab = 1 } }, { { id = 1 } })
		lead(here)
		assert(fake.kv.waitingLeader and fake.kv.waitingLeader.key == "w2", "the local window leads")
		assert(#here.colored == 1 and here.colored[1].color == "yellow", "the local tab is colored")
	end)

	check("links: a window on a remote host opens that host's dashboard, and no local card or request", function()
		fresh()
		local function click(cx: any, url: string)
			cx.opened, cx.focused = {}, {}
			cx.layout.snapshot = function()
				return {}
			end
			cx.layout.focus = function(_, pane: number)
				table.insert(cx.focused, pane)
			end
			function cx.new_block(_, kind: string, args: { string })
				table.insert(cx.opened, kind .. " " .. table.concat(args, " "))
				return 8
			end
			return fake.handlers.link({ url = url, pane = 5, mods = {} }, cx)
		end
		local remote = fakeCx("w1", "remote", { { pane = 5, tab = 1 } })
		assert(click(remote, "sterna://card/s1").handled)
		assert(remote.opened[1] == "sterna.dashboard waiting", "opened " .. tern.json.encode(remote.opened))
		assert(#fake.runsOf("sterna_waiting.py") == 0, "read a card of this machine")
		opened = nil

		local shown = fakeCx("w1", "remote", { { pane = 5, tab = 1 }, { pane = 7, tab = 1, block = "sterna.dashboard" } })
		assert(click(shown, "sterna://card/s1").handled)
		assert(#shown.opened == 0 and shown.focused[1] == 7, "opened a second dashboard")

		fake.kv.waitingRequest = { op = "open", pane = 7, target = 5, seq = 1, at = os.time() }
		assert(click(shown, "sterna://request").handled)
		assert(fake.kv.waitingRequestTaken == nil, "took this machine's request")
		assert(#shown.toasts == 1, "says why nothing happens")

		assert(click(remote, "https://example.com") == nil, "claimed a web link")
	end)

	check("runActions: a resume an unnamed omp blocks reserves again, then fails", function()
		fresh()
		fake.kv.waitingActions = tern.json.array({ { id = "r1", type = "resume", session = "s1", cwd = "/w", command = "omp --resume s1" } })
		local cx = fakeCx("w1", "local", {})
		local blocked = { status = 11, stderr = "sterna_focus: a running omp in /w may be writing this session\n" }
		runActions(cx, true)
		local runs = fake.runsOf("sterna_focus.py")
		assert(#runs == 1, "reserved " .. #runs .. " times")
		local err = fake.answer(runs[1], blocked)
		assert(err == nil, err)
		local entry = fake.kv.waitingResumes.r1
		assert(entry.retryAt and entry.blocked and not entry.result, "stored " .. tern.json.encode(entry))
		runActions(cx, true)
		assert(#fake.runsOf("sterna_focus.py") == 1, "reserved again before its time")
		assert(#fake.runsOf("sterna_waiting.py") == 0, "acked a blocked resume")
		-- Its time came, and the omp still says nothing after RESERVE_BLOCKED_S.
		fake.kv.waitingResumes = { r1 = { blocked = os.clock() - RESERVE_BLOCKED_S - 1, retryAt = os.clock() - 1 } }
		runActions(cx, true)
		runs = fake.runsOf("sterna_focus.py")
		assert(#runs == 2, "reserved " .. #runs .. " times")
		err = fake.answer(runs[2], blocked)
		assert(err == nil, err)
		assert(fake.kv.waitingResumes.r1.result == "failed", "stored " .. tern.json.encode(fake.kv.waitingResumes.r1))
		runActions(cx, true)
		local acks = fake.runsOf("sterna_waiting.py")
		assert(#acks == 1 and fake.has(acks[1].argv, "failed"), "acks: " .. #acks)
	end)

	check("Stop after reload requires a positive answer for the same session", function()
		fresh()
		table.clear(cardLive) -- the reload: this window drew nothing yet
		fake.kv.summary = { waiting = { panes = { ["5"] = { session = "s1" } } } }
		local about = CARD_ABOUT .. "5 for session s1. Seen…"
		local cx = fakeCx("w1", "local", { { pane = 5, tab = 1 }, { pane = 9, tab = 1 } })
		cx.canvas = { list = function() return { { pane = 9, owner = "sterna", about = about } } end }
		local closed = false
		cx.layout.close = function()
			closed = true
		end
		local function press()
			fake.handlers.canvas_action({ pane = 9, owner = "sterna", act = "card_stop_all", about = about }, cx)
		end
		local function stops(): number
			local n = 0
			for _, r in fake.runsOf("sterna_waiting.py") do
				n += if fake.has(r.argv, "stop") then 1 else 0
			end
			return n
		end
		refreshCards(cx) -- the first poll takes the card over
		press()
		press() -- repeating the original click is not confirmation
		assert(stops() == 0 and not closed, "a repeated press stopped waits")
		fake.question().event({ key = "stop", ev = "answer", value = "cancel" }, cx)
		assert(stops() == 0 and not closed, "cancel stopped waits")
		press()
		fake.kv.summary.waiting.panes["5"].session = "other"
		fake.question().event({ key = "stop", ev = "answer", value = "confirm" }, cx)
		assert(stops() == 0 and not closed, "stopped a replacement session")
		assert(#fake.runsOf("sterna_waiting.py") == 0, "replacement session must not even be queried")
	end)

	check("dashboard Stop cannot end a wait added or replaced while confirming", function()
		for _, current in { { { id = "w1" }, { id = "w2" } }, { { id = "w2" } } } do
			fresh()
			lastWaitingRequest = nil
			local cx = fakeCx("w", "local", { { pane = 9, block = KIND } })
			fake.kv.waitingRequest = {
				pane = 9, op = "stop", seq = 1, text = "sample", waits = { { id = "w1" } },
				args = { "stop", "--pane", "5", "--all" },
			}
			waitingRequest(cx)
			fake.question().event({ key = "stop", ev = "answer", value = "confirm" }, cx)
			local read = fake.runsOf("sterna_waiting.py")[1]
			assert(fake.has(read.argv, "list"))
			read.cx = cx
			assert(not fake.answer(read, { stdout = fake.json({ ok = true, panes = { { pane = 5, waits = current } } }) }))
			assert(#fake.runsOf("sterna_waiting.py") == 1 and #cx.toasts == 1, "stopped a changed set of waits")
		end
	end)

	check("Seen leaves unrelated waits stoppable before publication", function()
		fresh()
		local info = { pane = 1, title = "Session" }
		local cx = fakeCx("w", "local", { info })
		function cx.session.focused() return 1 end
		fake.mounts.rail = {}
		fake.kv.summary = { waiting = { panes = { ["1"] = { session = "a", on_me = true } } } }
		local card = { session_id = "a", pane = 1, live = true, on_you = { { id = "w1" } },
			waits = { { id = "w1", label = "Review" }, { id = "w2", label = "Watch" } } }
		fake.kv.waitingView = { sessions = { card } }
		rail = { pane = 1, session = "a", card = card, sig = cardSig("a", 1) }
		drawRail(cx, rail)
		railEvent({ key = "card_seen", ev = "action", value = rail.model.version }, cx)
		local call = fake.runsOf("sterna_waiting.py")[1]
		call.cx = cx
		assert(fake.has(call.argv, "mark-seen") and not fake.answer(call, { stdout = fake.json({ ok = true }) }))
		local remaining = fake.mounts.rail.model.waits
		rail = nil
		assert(#remaining == 1 and remaining[1].id == "w2")
	end)

	check("a card clears a stale branch when its pane leaves a repository", function()
		fresh()
		local cx = fakeCx("w", "local", { { pane = 1 } })
		local about = CARD_ABOUT .. "1 for session a. Seen…"
		local rendered
		cx.canvas = {
			list = function() return { { pane = 2, owner = "sterna", about = about } } end,
			set = function(_, _, opts) rendered = fake.text(opts.view) end,
		}
		cx.git = { repo = function() return { next = function(_, cb) cb(nil, "not a repository", cx) end } end }
		cardLive[2] = { shown = { branch = "obsolete-branch" } }
		refreshBranch(cx, 2, 1)
		assert(rendered and not string.find(rendered, "obsolete-branch", 1, true))
		cardLive[2] = nil
	end)

	-- Pane 5 shows session s1, pane 9 its card; `closed` collects the panes the layout closes.
	local function cardCx(busy: boolean): (any, { any }, { number })
		table.clear(cardLive)
		fake.kv.summary = { waiting = { panes = { ["5"] = { session = "s1" } } } }
		local panes = { { pane = 5, tab = 1, parked = false, busy = busy }, { pane = 9, tab = 1 } }
		local cx = fakeCx("w1", "local", panes)
		cx.canvas = { list = function() return {} end, set = function() end }
		local closed: { number } = {}
		function cx.layout.close(_, pane: number) table.insert(closed, pane) end
		return cx, panes, closed
	end

	check("card_close_session: a closable session's card closes its pane; park only parks it", function()
		fresh()
		local cx, panes, closed = cardCx(false)
		local about = CARD_ABOUT .. "5 for session s1. Seen…"
		local function dock(verdict: string): string
			local card = { session_id = "s1", waits = { { id = "w1" } }, has_record = true, close = { verdict = verdict, text = "x" } }
			return fake.text(cardDock(cx, 5, card))
		end
		assert(string.find(dock("safe"), "Close session", 1, true), "safe: " .. dock("safe"))
		assert(string.find(dock("park"), "Park session", 1, true), "park: " .. dock("park"))
		assert(not string.find(dock("keep"), "session", 1, true), "keep: " .. dock("keep"))
		local function view(verdict: string)
			fake.kv.waitingView = { sessions = { { pane = 5, live = true, session_id = "s1", close = { verdict = verdict, text = "park only: the agent is working" } } }, panes = {} }
		end
		local function closeClick()
			fake.handlers.canvas_action({ pane = 9, owner = "sterna", act = "card_close_session", about = about }, cx)
		end
		-- A button drawn while closable, pressed after the session turned park-only or busy: nothing closes.
		view("park")
		closeClick()
		assert(#closed == 0, "closed a park-only session: " .. tern.json.encode(closed))
		view("safe")
		panes[1].busy = true
		closeClick()
		assert(#closed == 0, "closed a working session: " .. tern.json.encode(closed))
		panes[1].busy = false
		closeClick()
		assert(#closed == 2 and closed[1] == 5 and closed[2] == 9, "closed: " .. tern.json.encode(closed))
		fake.handlers.canvas_action({ pane = 9, owner = "sterna", act = "card_park_session", about = about }, cx)
		assert(#cx.parkedPanes == 1 and cx.parkedPanes[1] == 5, "parked: " .. tern.json.encode(cx.parkedPanes))
		fake.kv.waitingView = nil
	end)

	check("card_close_done: a working session closes once a fresh read after its turn allows it", function()
		fresh()
		table.clear(closeAsked)
		local cx, panes, closed = cardCx(true)
		local about = CARD_ABOUT .. "5 for session s1. Seen…"
		local function dock(reason: string): string
			local card = { session_id = "s1", waits = { { id = "w1" } }, has_record = true, close = { verdict = "park", reason = reason, text = "x" } }
			return fake.text(cardDock(cx, 5, card))
		end
		local function arm()
			fake.handlers.canvas_action({ pane = 9, owner = "sterna", act = "card_close_done", about = about }, cx)
		end
		-- One poll after the turn: the read it starts; `between` runs before its answer,
		-- the card with `verdict`/`reason`.
		local function afterTurn(verdict: string, reason: string, state: string?, between: (() -> ())?)
			table.clear(closeAsked)
			local before = #fake.runsOf("sterna_waiting.py")
			closeDone(cx)
			local reads = fake.runsOf("sterna_waiting.py")
			assert(#reads == before + 1 and fake.has(reads[#reads].argv, "card"), "reads: " .. #reads - before)
			reads[#reads].cx = cx
			if between then
				between()
			end
			local card = { session_id = "s1", agent_state = state or "idle", close = { verdict = verdict, reason = reason, text = "park only: " .. reason } }
			assert(fake.answer(reads[#reads], { stdout = fake.json({ ok = true, card = card }) }) == nil)
		end
		assert(string.find(dock("busy"), "Close when done", 1, true), "busy: " .. dock("busy"))
		assert(not string.find(dock("job"), "Close when done", 1, true), "job: " .. dock("job"))
		arm()
		-- Armed, it can be taken back whatever the verdict says by now.
		assert(string.find(dock("work"), "Keep open", 1, true), "armed: " .. dock("work"))
		table.clear(closed)
		local runs = #fake.runsOf("sterna_waiting.py")
		closeDone(cx)
		assert(#fake.runsOf("sterna_waiting.py") == runs, "read mid-turn")
		panes[1].busy = false
		afterTurn("park", "busy", "working") -- the pane is idle, the session not yet
		-- While the read runs the window switches to a remote host with a pane 5 of
		-- its own, or the pane takes up another session: nothing closes.
		local localHost = cx.hosts.current
		afterTurn("safe", "prompt", nil, function()
			cx.hosts.current = function()
				return { id = 1, name = "remote", kind = "remote", current = true, sessions = {}, panes = {} }
			end
		end)
		cx.hosts.current = localHost
		afterTurn("safe", "prompt", nil, function()
			fake.kv.summary = { waiting = { panes = { ["5"] = { session = "s2" } } } }
		end)
		assert(#closed == 0, "closed another pane: " .. tern.json.encode(closed))
		fake.kv.summary = { waiting = { panes = { ["5"] = { session = "s1" } } } }
		afterTurn("safe", "prompt")
		assert(#closed == 1 and closed[1] == 5, "closed: " .. tern.json.encode(closed))
		assert(fake.kv["closeWhenDone:w1"] == nil, "still armed: " .. tern.json.encode(fake.kv["closeWhenDone:w1"]))
		-- Still park only once the turn is over: it stays open and says why.
		arm()
		table.clear(closed)
		afterTurn("park", "turn")
		assert(#closed == 0 and fake.kv["closeWhenDone:w1"] == nil, "park only: " .. tern.json.encode(closed))
		assert(string.find(cx.toasts[#cx.toasts], "left the session open", 1, true), "toast: " .. tostring(cx.toasts[#cx.toasts]))
		-- Parking it takes the arm back: a parked pane never closes.
		arm()
		fake.handlers.canvas_action({ pane = 9, owner = "sterna", act = "card_park_session", about = about }, cx)
		assert(fake.kv["closeWhenDone:w1"] == nil, "armed after park")
	end)

	check("openCard: an out-of-date recap is written fresh once, with links and no last exchange under it", function()
		fresh()
		table.clear(cardLive)
		local cx = fakeCx("w1", "local", { { pane = 5, tab = 1 } })
		local views: { string } = {}
		local open = false
		cx.canvas = {
			list = function()
				return if open then { { pane = 9, owner = "sterna", about = CARD_ABOUT .. "5 for session s1. Seen…" } } else {}
			end,
			open = function(_, spec: any)
				open = true
				table.insert(views, fake.text(spec.view))
				return 9
			end,
			set = function(_, _pane: number, change: any)
				table.insert(views, fake.text(change.view))
			end,
		}
		cx.layout.float = function()
			return true
		end
		cx.layout.focus = function() end
		cx.agents = {
			transcript = function()
				return { { role = "user", text = "ship it" }, { role = "assistant", text = "shipped" } }
			end,
		}
		openCard(cx, 5, "s1", true)
		local function reads(verb: string): { any }
			local found = {}
			for _, r in fake.runsOf("sterna_waiting.py") do
				if fake.has(r.argv, verb) then
					r.cx = cx
					table.insert(found, r)
				end
			end
			return found
		end
		local cards = reads("card")
		assert(#cards == 2, "card reads: " .. #cards)
		local stale = { session_id = "s1", provider = "omp", recap = "Old goal.", recap_stale = true,
			links = { { url = "https://example.com/a", label = "the docs" } } }
		local full = if fake.has(cards[1].argv, "--cached") then cards[2] else cards[1]
		local err = fake.answer(full, { stdout = fake.json({ ok = true, card = stale }) })
		assert(err == nil, err)
		local shown = views[#views]
		for _, want in { "Earlier recap", "Old goal.", "Writing a fresh recap…", "Links", "the docs" } do
			assert(string.find(shown, want, 1, true), "missing " .. want .. " in: " .. shown)
		end
		assert(not string.find(shown, "Last exchange", 1, true), "a recap shows the last exchange: " .. shown)
		local recaps = reads("recap")
		assert(#recaps == 1, "recap runs: " .. #recaps)
		err = fake.answer(recaps[1], { stdout = fake.json({ ok = true, recap = "New goal. Next: test." }) })
		assert(err == nil, err)
		local again = reads("card")
		assert(#again == 3 and fake.has(again[3].argv, "--cached"), "card reads after the recap: " .. #again)
		err = fake.answer(again[3], { stdout = fake.json({ ok = true, card = { session_id = "s1", provider = "omp", recap = "New goal. Next: test.", recap_stale = false } }) })
		assert(err == nil, err)
		shown = views[#views]
		assert(string.find(shown, "New goal. Next: test.", 1, true), "fresh recap not shown: " .. shown)
		assert(not string.find(shown, "Writing a fresh", 1, true), "still writing: " .. shown)
		assert(not string.find(shown, "Last exchange", 1, true), "a fresh recap still shows the last exchange: " .. shown)
		assert(#reads("recap") == 1, "wrote another recap")
	end)

	check("refreshCards: an idle session's open card gets a recap after 3 prompts and its labels, once", function()
		fresh()
		table.clear(cardLive)
		local cx = fakeCx("w1", "local", { { pane = 5, tab = 1 } })
		local views: { string } = {}
		cx.canvas = {
			list = function()
				return { { pane = 9, owner = "sterna", about = CARD_ABOUT .. "5 for session s1. Seen…" } }
			end,
			set = function(_, _pane: number, change: any)
				table.insert(views, fake.text(change.view))
			end,
		}
		cx.agents = { transcript = function() return {} end }
		cardLive[9] = { sig = "old", cachedAt = 0, fullAt = os.time(), busy = false }
		local function runs(verb: string): { any }
			local found = {}
			for _, r in fake.runsOf("sterna_waiting.py") do
				if r.argv[#r.argv - 2] == verb or (verb == "card" and fake.has(r.argv, "card")) then
					r.cx = cx
					table.insert(found, r)
				end
			end
			return found
		end
		local card = { session_id = "s1", provider = "omp", agent_state = "idle", recap = "Old.", recap_stale = true,
			prompts_since_recap = 2, labels_enabled = true, labels_current = false, labels = { "your call" } }
		refreshCards(cx)
		local reads = runs("card")
		assert(#reads == 1, "card reads: " .. #reads)
		assert(fake.answer(reads[1], { stdout = fake.json({ ok = true, card = card }) }) == nil)
		assert(not string.find(views[#views], "your call", 1, true), "an older turn's label: " .. views[#views])
		assert(#runs("recap") == 0, "a recap after 2 prompts")
		local labels = runs("labels")
		assert(#labels == 1, "labels runs: " .. #labels)
		assert(fake.answer(labels[1], { stdout = fake.json({ ok = true, enabled = true, labels = { s1 = { "your call" } }, errors = {} }) }) == nil)
		reads = runs("card")
		assert(#reads == 2 and fake.has(reads[2].argv, "--cached"), "card reads after labels: " .. #reads)
		local labelled = table.clone(card)
		labelled.labels, labelled.labels_current, labelled.prompts_since_recap = { "your call" }, true, 3
		assert(fake.answer(reads[2], { stdout = fake.json({ ok = true, card = labelled }) }) == nil)
		assert(string.find(views[#views], "your call", 1, true), "no label in: " .. views[#views])
		cardLive[9].cachedAt = 0
		refreshCards(cx)
		reads = runs("card")
		assert(fake.answer(reads[3], { stdout = fake.json({ ok = true, card = labelled }) }) == nil)
		assert(#runs("recap") == 1, "no recap after 3 prompts")
		assert(#runs("labels") == 1, "asked for current labels again")
	end)

end)() end
