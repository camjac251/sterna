import QtQuick
import "../contents/ui/Notifications.js" as Notifications

QtObject {
    id: properties
    property double seed: 1369058429
    property int example: 0
    property var oldRows: []
    property var records: []
    property var trayAccounts: []
    property var measurements: ({})
    property var compact: null
    property var popup: null
    property var tray: null
    property var section: null
    property int phase: 0
    function random(n) {
        seed = (seed * 1664525 + 1013904223) >>> 0
        return seed % n
    }
    function check(ok, message) {
        if (!ok) throw new Error(message + "; seed=" + seed + "; example=" + example)
    }
    function all(item, predicate) {
        var out = []
        if (predicate(item)) out.push(item)
        var kids = item.children || []
        for (var i = 0; i < kids.length; i++) out = out.concat(all(kids[i], predicate))
        return out
    }
    function health(app) {
        var months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        for (var i = 0; i < 80; i++) {
            // Cross midnight in both directions; expected dates never depend on the wall clock.
            var now = new Date(2027, random(12), 2 + random(26), i % 2 ? 0 : 23, random(60)).getTime()
            var ago = [0, 899999, 900000, 900001, 86400000 + random(86400000)][i % 5]
            var checked = new Date(now - ago)
            var chars = []
            for (var c = 0; c < 70 + random(170); c++) chars.push(c % 3 ? "🧪" : "x")
            var input = chars.join("") + "\n  tail\ttrace"
            var expectedChars = chars.concat([" ", "t", "a", "i", "l", " ", "t", "r", "a", "c", "e"])
            var expectedError = expectedChars.length > 120 ? expectedChars.slice(0, 119).join("") + "…" : expectedChars.join("")
            var partial = i % 3 !== 0
            var staleScan = i % 4 === 0
            var value = app.waitingHealth({ checked_at: checked.toISOString(), error: input,
                error_kind: partial ? "partial" : "failed",
                agents_stale_since: staleScan ? checked.toISOString() : null }, now, 0)
            var clock = String(checked.getHours()).padStart(2, "0") + ":" + String(checked.getMinutes()).padStart(2, "0")
            var sameDay = new Date(now).getDate() === checked.getDate()
            var since = sameDay ? clock : months[checked.getMonth()] + " " + checked.getDate() + ", " + clock
            var prefix = partial && ago <= 900000 ? "⚠ Last check: " : "⚠ Waits not checked since " + since + ": "
            var suffix = partial && ago <= 900000 && staleScan ? " · session scan stale since " + since : ""
            check(value.text === prefix + expectedError + suffix, "health preserves full Unicode and the correct local day: " + value.text)
            check(value.uncertain === (!partial || ago > 900000 || staleScan), "only failed/stale checks make counts uncertain")
        }
    }
    function notifications() {
        var now = new Date(2027, 0, 8, 12).getTime()
        for (var e = 0; e < 60; e++) {
            var accounts = [], working = [], blocked = []
            var count = 2 + random(10)
            var reset = now + 86400000
            for (var i = 0; i < count; i++) {
                accounts.push({ id: "codex", ok: true, sourceScope: "a".repeat(64),
                    accountEmail: "a" + i + "@test.invalid", primary: { usedPercent: 80 + random(20), resetsAt: new Date(reset).toISOString() } })
                working.push({ provider: "omp", sessionId: "s" + i, state: "working" })
                blocked.push({ provider: "omp", sessionId: "s" + i, state: "blocked" })
            }
            var first = Notifications.usage({}, accounts, now, true)
            check(first.events.length === count, "each high account alerts independently")
            var initial = Notifications.agents(null, working, true, now)
            var transitioned = Notifications.agents(initial.state, blocked, true, now)
            var grouped = Notifications.batch(first.events.concat(transitioned.events))
            check(grouped.length === 2, "a poll dispatches one notification per kind, not one per account")
            check(grouped[0].events.length === count && grouped[1].events.length === count,
                "batch retains every account and blocked session")
            var usageState = first.state
            for (var u = 0; u < first.events.length; u++) usageState = Notifications.delivery(usageState, first.events[u], false, now)
            var agentState = Notifications.agentDelivery(transitioned.state, grouped[1], false, now)
            var delay = 1 + random(599999)
            check(Notifications.usage(usageState, accounts, now + delay, true).events.length === 0,
                "failed deliveries do not pile up on every poll")
            check(Notifications.agents(agentState, blocked, true, now + delay).events.length === 0,
                "failed agent batch waits for retry time")
            var retry = Notifications.usage(usageState, accounts, now + 600000, true)
            check(retry.events.length === count, "usage retry becomes eligible after ten minutes")
            check(Notifications.agents(agentState, blocked, true, now + 600000).events.length === count,
                "every failed blocked session retries after ten minutes")
            usageState = retry.state
            for (var d2 = 0; d2 < retry.events.length; d2++) usageState = Notifications.delivery(usageState, retry.events[d2], true, now + 600000)
            var jitter = random(899999)
            for (var a = 0; a < accounts.length; a++) accounts[a].primary.resetsAt = new Date(reset + jitter).toISOString()
            check(Notifications.usage(usageState, accounts, now + 600001, true).events.length === 0,
                "reset timestamp jitter must not rearm delivered alerts")
            var win = { usedPercent: 30, windowMinutes: 300, resetsAt: new Date(now + 18000000 * (1 - (3 + random(21)) / 100)).toISOString() }
            check(Notifications.usage({}, [{ id: "codex", ok: true, sourceScope: "a".repeat(64), primary: win }], now, true).events.length === 0,
                "no projection warning before a quarter of the window elapsed")
            var elapsed = 25 + random(50)
            var used = elapsed + 1 + random(79 - elapsed)
            var settled = { usedPercent: used, windowMinutes: 300,
                resetsAt: new Date(now + 18000000 * (1 - elapsed / 100)).toISOString() }
            var projection = Notifications.usage({}, [{ id: "codex", ok: true,
                sourceScope: "a".repeat(64), primary: settled }], now, true)
            check(projection.events.length === 1 && projection.events[0].level === 1,
                "settled projected exhaustion below 80% actual use emits a projection-only alert")
        }
    }
    function begin(app, fixture, panel, full, settings) {
        compact = panel; popup = full; tray = settings
        health(app); notifications()
        section = fixture.find(popup, "agentsSection")[0]
        check(!!section, "Agents section exists")
        for (var i = 0; i < 12; i++) {
            var state = i % 4 === 0 ? "working" : i % 4 === 1 ? "blocked" : "idle"
            var age = i === 2 ? 60001 + random(239998) : random(600001)
            records.push({ provider: "omp", sessionId: "generated-" + i, state: state,
                stateChangedAt: app.nowMs - age, cwd: "/workspace/project", host: "<b>host</b> " + i,
                windowTitle: "Task " + i, lastPrompt: "searchneedle" + i + " <b>literal</b>", model: "model-" + i,
                recent: [{ role: "assistant", text: "A turn for searchneedle" + i }] })
        }
        app.agentSnapshot = { agents: records, counts: { working: 3, blocked: 3, idle: 6, total: 12 } }
        phase = 1
    }
    function step(app, fixture) {
        if (phase === 1) {
            oldRows = all(popup, function(o) { return o.waitingHoverText !== undefined })
            check(oldRows.length === records.length, "one persistent row per agent")
            for (var i = 0; i < oldRows.length; i++) {
                var row = oldRows[i], age = app.nowMs - row.record.stateChangedAt
                check(row.recentlyIdle === (row.record.state === "idle" && age < 300000), "idle feedback lasts five minutes")
                if (row.record.state === "idle" && age < 300000)
                    check(Math.abs(row._idleFreshness - (1 - age / 300000)) < 0.00001, "idle feedback fades continuously")
                var labels = all(row, function(o) { return o.text === row.record.host })
                check(labels.length === 1, "external host label is shown")
                var reference = Qt.createQmlObject('import QtQuick\nText { textFormat: Text.PlainText; visible: false }', popup)
                reference.text = row.record.host; reference.font = labels[0].font
                check(Math.abs(labels[0].implicitWidth - reference.implicitWidth) < 1,
                    "external host markup is displayed literally, not interpreted as rich text")
                reference.destroy()
            }
            for (var trial = 0; trial < 8; trial++) {
                var picked = random(records.length)
                section.peekKey = ""; section.selectAt(picked); section.togglePeek()
                var selected = section.flatAgents[picked]
                var key = JSON.stringify([selected.provider, selected.sessionId])
                var replaced = JSON.parse(JSON.stringify(records)).reverse()
                for (var k = 0; k < replaced.length; k++) replaced[k].stateChangedAt = app.nowMs - random(600000)
                app.agentSnapshot = { agents: replaced, counts: { working: 3, blocked: 3, idle: 6, total: 12 } }
                check(section.selectedIndex >= 0 && section.flatAgents[section.selectedIndex].sessionId === selected.sessionId
                    && section.peekKey === key, "poll reordering keeps selection and peek attached to the same session")
            }
            oldRows = all(popup, function(o) { return o.waitingHoverText !== undefined })
            phase = 2
        }
        if (phase === 2) {
            if (example >= 40) return true
            // The public filter changes visibility, not row identity, including unmatched queries.
            section.filterText = example % 3 === 0 ? "does-not-exist" : "searchneedle" + random(records.length)
            var expectedIds = records.filter(function(record) {
                return record.lastPrompt.toLowerCase().indexOf(section.filterText) >= 0
            }).map(function(record) { return record.sessionId }).sort()
            check(example % 3 === 0 ? expectedIds.length === 0
                : expectedIds.length > 0 && expectedIds.length < records.length,
                "generated query has independently known positive and negative matches")
            var fresh = all(popup, function(o) { return o.waitingHoverText !== undefined })
            check(fresh.length === oldRows.length && fresh.every(function(o, n) { return o === oldRows[n] }),
                "typing preserves delegates and open row state")
            var visibleIds = fresh.filter(function(item) { return item.visible })
                .map(function(item) { return item.record.sessionId }).sort()
            check(JSON.stringify(visibleIds) === JSON.stringify(expectedIds),
                "visible filtered rows equal independently predicted session IDs")
            for (var r = 0; r < fresh.length; r++) {
                var item = fresh[r]
                if (expectedIds.indexOf(item.record.sessionId) < 0) continue
                var evidence = section.filterSnippets(item.record, ["windowTitle", "model"])
                check(evidence.join("\n").indexOf("<b>") >= 0, "every hidden-field match has highlighted evidence")
                check(evidence.join("\n").indexOf("<b>literal</b>") < 0, "external markup remains escaped")
            }
            var expectedLines = {}
            var waitSessions = records.map(function(record, index) {
                var line = (index + example) % 2 ? "wait-" + example + "-" + index : ""
                expectedLines[record.sessionId] = line
                return { session_id: record.sessionId, ball: "on_machine", line: line }
            })
            app.applyWaitingView({ sessions: waitSessions, health: { checked_at: new Date().toISOString() } })
            for (var t = 0; t < fresh.length; t++) {
                var record = fresh[t].record
                var cwd = record.cwd + "  (" + record.host + ")\nclick to focus · peek button or Space for recent messages"
                var line = expectedLines[record.sessionId]
                check(fresh[t].waitingHoverText === (line ? line + "\n" : "") + cwd,
                    "waiting tooltip omits an absent line instead of leading with a blank line")
            }
            // A missing usage window disappears, and returns with the same saved meter key.
            var present = example % 2 === 0
            var providers = []
            measurements = {}
            for (var p = 0; p < 2; p++) {
                var email = "a" + p + "@test.invalid"
                var primary = example % 3 === 0 ? 0 : example % 3 === 1 ? -1 - random(50) : 1 + random(100)
                var secondary = random(101)
                if (present) measurements[email + "|primary"] = primary
                measurements[email + "|secondary"] = secondary
                providers.push({ id: "codex", ok: true, accountEmail: email,
                    primary: present ? { usedPercent: primary, windowMinutes: 300 } : null,
                    secondary: { usedPercent: secondary, windowMinutes: 10080 } })
            }
            app.snapshot = { providers: providers }
            compact.width = 100 + random(500)
            fixture.check(compact.groups.length === (present ? 2 : 0), "no permanent dash for an absent window")
            var badges = all(compact, function(o) { return o.z === 10 && o.border !== undefined && String(o.color) === "#ef4444" })
            check(badges.length === 1, "legacy badge exists as a distinct corner indicator")
            check(badges[0].visible === (!compact.stateDotsVisible), "legacy blocked badge never overlaps state dots")
            // Configure independent account meters from a legacy all-accounts flag.
            trayAccounts = []
            var accountCount = 2 + random(5)
            for (var a = 0; a < accountCount; a++) trayAccounts.push({ id: "codex", accountEmail: "account+" + a + "@test.invalid",
                primary: { usedPercent: random(101) } })
            tray.accounts = { codex: trayAccounts, claude: [] }; tray.accountsLoading = false; tray.accountsError = ""
            tray.cfg_trayIndicators = ["codex:primary", "claude:secondary"]
            tray.cfg_trayOverPaceOnly = ["codex:primary", "claude:secondary"]
            phase = 3
            return false
        }
        if (phase === 3) {
            var sections = all(popup, function(o) { return o.nestIndent !== undefined })
            check(sections.length === 3, "pool plus two accounts render together")
            for (var s = 0; s < sections.length; s++) {
                var provider = sections[s]
                var windows = all(provider, function(o) { return o.resetText !== undefined && o.pct !== undefined })
                check(windows.length > 0, "provider has visible window rows: " + JSON.stringify(provider.record) + " visibleRows=" + JSON.stringify(provider.visibleRows))
                for (var w = 0; w < windows.length; w++) {
                    var x = windows[w].mapToItem(provider, 0, 0).x
                    check(Math.abs(x - (provider.record.composite ? 0 : provider.nestIndent)) < 1,
                        "account usage rows indent below the pool, whose rows stay flush")
                    if (!provider.record.composite) {
                        var measured = measurements[provider.record.accountEmail + "|" + windows[w].modelData.slot]
                        check(windows[w].pct === Math.max(0, Math.min(100, measured)),
                            "usage bar clamps a measured value without changing its meaning")
                        check((windows[w].resetText.indexOf("not started") === 0) === (measured === 0),
                            "only measured zero, not a negative value clamped to zero, means not started")
                    }
                }
            }
            var meters = all(tray, function(o) { return o.key !== undefined && o.overPaceOn !== undefined && String(o.key).indexOf("codex:account") === 0 })
            check(meters.length === trayAccounts.length, "one account meter per reported window: " + meters.length + "/" + trayAccounts.length + " accounts=" + JSON.stringify(tray.accounts) + " detected=" + JSON.stringify(tray.detected) + " loading=" + tray.accountsLoading)
            var chosen = random(meters.length)
            for (var m = 0; m < meters.length; m++) check(meters[m].overPaceOn, "legacy over-pace flag covers every account")
            var boxes = meters[chosen].children.filter(function(o) { return o.text === "only if proj > 100%" })
            check(boxes.length === 1, "account has its over-pace checkbox")
            boxes[0].toggle(); boxes[0].toggled()
            check(tray.cfg_trayOverPaceOnly.indexOf("claude:secondary") >= 0, "editing one account preserves another provider")
            check(tray.cfg_trayOverPaceOnly.indexOf("codex:primary") < 0, "legacy flag is expanded before changing one account")
            for (var k = 0; k < trayAccounts.length; k++) {
                var key = "codex:" + encodeURIComponent(trayAccounts[k].accountEmail) + ":primary"
                check((tray.cfg_trayOverPaceOnly.indexOf(key) >= 0) === (k !== chosen), "only the chosen account's over-pace filter changes")
            }
            example++; phase = 2
        }
        return false
    }
}
