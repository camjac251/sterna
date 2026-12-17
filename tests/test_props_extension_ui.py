"""Generated consumer properties for the omp host and the Plasma UI."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from props import fixes

ROOT = Path(__file__).resolve().parents[1]
QML = shutil.which("qml6") or shutil.which("qml") or "/usr/lib/qt6/bin/qml"
PLUGIN = ROOT / "build/package/contents/ui/process/libsternaprocess.so"


class ExtensionUiProperties(unittest.TestCase):
    @unittest.skipUnless(shutil.which("bun"), "needs Bun")
    @fixes("79a409f", "ee0b96d", "9638f82", "255a6b8", "8f81d10", "e1da098", "57c1df6",
           "c60debb", "5002d40", "64e4bcb", "172706d", "a644d17", "34f1fc7", "8287573",
           "a59ff88", "9ae380e", "b737d4e", "c391c6e", "c72c19f", "ff337d5", "304a70c", "10eb3ce")
    def test_generated_extension_host(self):
        with tempfile.TemporaryDirectory(prefix="sterna-extension-properties-") as temporary:
            env = dict(os.environ, XDG_STATE_HOME=temporary, OMP_AGENT_DIR=temporary,
                       PI_CODING_AGENT_DIR="", TERN_PANE="",
                       EXTENSION=str(ROOT / "omp-extension/waitingfor.ts"))
            result = subprocess.run(
                ["bun", "test", "--preload", str(ROOT / "tests/omp_host_stub.mjs"),
                 str(ROOT / "tests/props_extension_ui.mjs")], env=env,
                capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            report = next(json.loads(line) for line in (result.stdout + result.stderr).splitlines()
                          if line.startswith('{"examples":'))
            self.assertEqual(report["examples"], 40)

    @unittest.skipUnless(Path(QML).is_file() and PLUGIN.is_file(), "needs built native plugin and Qt QML")
    @fixes("4ce88ae", "33bf7b7", "fa219ad", "62f2b05", "30301f6",
           "baf18ab", "34a556a", "1319d3d", "cc45662", "329c210", "e2ed26e")
    def test_generated_plasma_consumers(self):
        import test_sterna_main as main_fixture

        scenario = r"""
                if (fixture.freshFetches < 1 || app.cacheRestoring || app.loading) return
                if (fixture.stage === 0) {
                    fixture.compact = app.compactRepresentation.createObject(fixture, { width: 400, height: 24 })
                    fixture.popup = app.fullRepresentation.createObject(fixture, { width: 700, height: 600 })
                    app.requestedTab = "agents"
                    var component = Qt.createComponent(Qt.resolvedUrl("ui/configTray.qml"))
                    fixture.section = component.createObject(fixture, { width: 700, height: 600 })
                    check(fixture.section, component.errorString())
                    var propComponent = Qt.createComponent(PROPERTY_URL)
                    fixture.tip = propComponent.createObject(fixture)
                    check(fixture.tip, propComponent.errorString())
                    fixture.stage = 1
                    return
                }
                if (fixture.stage === 1) {
                    if (fixture.section.accountsLoading || fixture.section.activeCommand) return
                    fixture.tip.begin(app, fixture, fixture.compact, fixture.popup, fixture.section)
                    fixture.stage = 2
                    return
                }
                Plasmoid.configuration.showAgentStateDots = fixture.tip.example % 2 === 0
                if (fixture.tip.phase === 2) {
                    var tabs = findAll(fixture.popup, function(o) { return String(o).indexOf("TabBar") >= 0 })[0]
                    app.requestedTab = "agents"
                    tabs.currentIndex = 0
                    fixture.popup.forceActiveFocus()
                    // R belongs to Usage's refresh shortcut, not the printable filter domain.
                    var letter = fixture.tip.example % 25
                    keyboard.keyClick(Qt.Key_A + letter + (letter >= 17 ? 1 : 0))
                    check(tabs.currentIndex === 1, "typing after a manual Usage tab click returns to Agents")
                }
                if (fixture.tip.step(app, fixture)) {
                    console.log("PASS actual main generated UI properties seed=1369058429")
                    Qt.exit(0)
                }
        """.replace("PROPERTY_URL", json.dumps((ROOT / "tests/props_extension_ui.qml").as_uri()))
        main_fixture.MainLifecycleTest.applet(self, scenario, {
            "configuration": {"showAgents": True, "agentBlockedBadge": True, "showComposite7d": True,
                              "trayIndicators": ["codex:primary"]},
            "fetchDelay": 0,
        }, views="popup")

    @unittest.skipUnless(Path(QML).is_file() and PLUGIN.is_file(), "needs built native plugin and Qt QML")
    @fixes("8ac89c9")
    def test_generated_empty_wait_reads_preserve_last_known_state(self):
        import test_sterna_main as main_fixture

        main_fixture.MainLifecycleTest.applet(self, r"""
                if (fixture.freshFetches < 1 || app.cacheRestoring || app.loading || app.waitingRequest) return
                if (fixture.stage === 0) {
                    Plasmoid.configuration.ternIntegration = true
                    fixture.stage = 1
                    return
                }
                if (fixture.stage % 2 === 1) {
                    var count = ((fixture.stage * 1103515245 + 12345) >>> 0) % 500 + 1
                    app.applyWaitingView({ counts: { on_me: count }, sessions: [{
                        session_id: "s" + fixture.stage, ball: "on_me", line: "waiting " + fixture.stage }],
                        health: { checked_at: new Date(Date.now() - 1200000).toISOString() } })
                    fixture.oldCommand = JSON.stringify([app.waitingOnMeCount, app.waitingBySession])
                    app.refreshWaitingView()
                    fixture.stage++
                    return
                }
                check(JSON.stringify([app.waitingOnMeCount, app.waitingBySession]) === fixture.oldCommand,
                    "empty file read preserves counts and session markers: example " + fixture.stage)
                check(app.waitingUncertain && app.waitingWarning.indexOf("⚠ Waits not checked since ") === 0,
                    "retained view still ages, rather than pretending nothing waits")
                if (fixture.stage >= 40) {
                    console.log("PASS actual main generated empty reads seed=1103515245")
                    Qt.exit(0)
                }
                fixture.stage++
        """, {"fetchDelay": 0})

    @unittest.skipUnless(Path(QML).is_file() and PLUGIN.is_file(), "needs built native plugin and Qt QML")
    @fixes("33bf7b7")
    def test_generated_helper_timeouts_and_recovery(self):
        import test_sterna_main as main_fixture

        main_fixture.MainLifecycleTest.applet(self, r"""
                if (fixture.stage === 0) {
                    var runner = Qt.createQmlObject('import QtQuick\nimport "ui/process" as Process\nProcess.CommandRunner {}', fixture)
                    var seed = 858783849
                    var iteration = 0, slow = true, seen = {}
                    function random(n) { seed = (seed * 1664525 + 1013904223) >>> 0; return seed % n }
                    function next() {
                        if (iteration === 30) { fixture.stage = 2; fixture.since = fixture.ticks; return }
                        runner.timeoutMs = slow ? 20 + random(20) : 1000
                        runner.run(slow ? "printf before" + iteration + "; sleep 0.3" : "printf recovered" + iteration)
                    }
                    runner.finished.connect(function(command, code, stdout, stderr) {
                        try {
                            check(!seen[command], "each helper command completes exactly once; seed=" + seed)
                            seen[command] = true
                            if (slow) check(code !== 0 && stderr.indexOf("timed out") >= 0,
                                "stalled helper reports timeout instead of hanging; seed=" + seed)
                            else {
                                check(code === 0 && stdout === "recovered" + iteration && stderr === "",
                                    "a later helper succeeds independently after timeout; seed=" + seed)
                                iteration++
                            }
                            slow = !slow; next()
                        } catch (error) { console.error("FAIL " + error.message); Qt.exit(1) }
                    })
                    fixture.stage = 1; next()
                } else if (fixture.stage === 2 && fixture.ticks - fixture.since >= 6) {
                    console.log("PASS actual main helper timeout properties seed=858783849")
                    Qt.exit(0)
                }
        """, {"fetchDelay": 0})

    @unittest.skipUnless(Path(QML).is_file() and PLUGIN.is_file(), "needs built native plugin and Qt QML")
    @fixes("329c210")
    def test_generated_backend_paths_reach_process_unchanged(self):
        import test_sterna_main as main_fixture

        paths = ["/backend-" + str(i * 7919) + suffix for i, suffix in enumerate(
            [" space", "'quote", '"double', "$(printf substituted)", ";printf injected",
             "\nnewline", "\\slash", "🧪unicode"] * 2)]
        scenario = r"""
                if (fixture.freshFetches < 1 || app.cacheRestoring || app.loading) return
                var paths = PATH_INPUTS
                if (fixture.stage > 0) check(app.snapshot.cliVersion === paths[fixture.stage - 1],
                    "configured CLI path arrives as one literal argv element: " + paths[fixture.stage - 1])
                if (fixture.stage === paths.length) {
                    console.log("PASS actual main literal backend paths")
                    Qt.exit(0)
                }
                Plasmoid.configuration.cliPath = paths[fixture.stage++]
        """.replace("PATH_INPUTS", json.dumps(paths))
        main_fixture.MainLifecycleTest.applet(self, scenario, {"fetchDelay": 0})

    @unittest.skipUnless(Path(QML).is_file() and PLUGIN.is_file(), "needs built native plugin and Qt QML")
    @fixes("da77fdc")
    def test_generated_shared_cache_retains_metadata_not_old_rotation(self):
        import test_sterna_main as main_fixture

        snapshots, expected = [], []
        version, percent = "", 0
        seed = 3665669324
        for i in range(30):
            seed = (seed * 1664525 + 1013904223) & 0xFFFFFFFF
            shared = i % 3 != 0
            usage = seed % 100
            mode = ["FILL", "TARGET", "BURN", "IDLE"][seed % 4]
            row = {"providers": [{"id": "codex", "ok": True, "sourceScope": "a" * 64,
                                   "primary": {"usedPercent": usage}}],
                   "codexRotation": {"mode": mode, "operatingMode": "auto"}}
            if shared:
                row.update(cacheOnly=True, sharedCache=True)
                if i % 2:
                    row.update(cliVersion=None, forecast=None)
            else:
                version, percent = f"1.{i}.{seed % 999}", seed % 101
                row.update(cliVersion=version, forecast={"ok": True, "signal": {
                    "deadlineAt": "2099-01-01T12:00:00Z", "percent": percent}})
            snapshots.append(row)
            expected.append({"version": version, "percent": percent, "mode": mode, "usage": usage})
        scenario = r"""
                if (fixture.freshFetches < 1 || app.cacheRestoring || app.loading) return
                var expected = EXPECTED_INPUTS[fixture.stage]
                check(app.snapshot.cliVersion === expected.version
                    && app.snapshot.forecast.signal.percent === expected.percent,
                    "claim-refusal cache retains this backend's network metadata: stage " + fixture.stage)
                check(app.snapshot.codexRotation.mode === expected.mode
                    && app.snapshot.providers[0].primary.usedPercent === expected.usage,
                    "shared cache adopts current usage and local rotation, never old badges")
                if (++fixture.stage === EXPECTED_INPUTS.length) {
                    console.log("PASS actual main shared cache properties seed=3665669324")
                    Qt.exit(0)
                }
                app.refresh(true)
        """.replace("EXPECTED_INPUTS", json.dumps(expected))
        main_fixture.MainLifecycleTest.applet(self, scenario, {
            "fetchDelay": 0, "freshSnapshots": {"/backend-a": snapshots}})

    @unittest.skipUnless(Path(QML).is_file() and PLUGIN.is_file(), "needs built native plugin and Qt QML")
    @fixes("e726af9")
    def test_generated_forecast_deadlines_use_client_local_date(self):
        import datetime as dt
        from unittest import mock
        import test_sterna_main as main_fixture

        months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
        for timezone, offset in [("UTC", 0), ("Etc/GMT-5", 5), ("Etc/GMT+8", -8)]:
            seed, cases = 3878078745, []
            for i in range(40):
                seed = (seed * 1664525 + 1013904223) & 0xFFFFFFFF
                deadline = dt.datetime(2027 + i % 3, 1 + seed % 12, 1 + seed % 28,
                                       seed % 24, seed % 60, tzinfo=dt.timezone.utc)
                now = deadline - dt.timedelta(minutes=1 + seed % 780)
                local_deadline = deadline + dt.timedelta(hours=offset)
                local_now = now + dt.timedelta(hours=offset)
                stamp = local_deadline.strftime("%H:%M")
                if local_deadline.date() != local_now.date():
                    stamp = f"{months[local_deadline.month - 1]} {local_deadline.day}, {stamp}"
                cases.append({"deadline": deadline.isoformat(), "now": int(now.timestamp() * 1000),
                              "prefix": f"by {stamp} (", "percent": seed % 101})
            scenario = r"""
                var cases = GENERATED_CASES
                for (var c = 0; c < cases.length; c++) {
                    var item = cases[c]
                    var label = "publisher's Friday window " + c
                    var text = app.formatCodexForecast({ ok: true, signal: {
                        deadlineAt: item.deadline, windowLabel: label, percent: item.percent } }, item.now)
                    check(text.indexOf(item.prefix) === 0 && text.indexOf(label) < 0,
                        "forecast deadline uses the client's date/clock, not the publisher's window: " + text)
                }
                console.log("PASS actual main local forecast deadlines")
                Qt.exit(0)
            """.replace("GENERATED_CASES", json.dumps(cases))
            with self.subTest(timezone=timezone), mock.patch.dict(os.environ, {"TZ": timezone}):
                main_fixture.MainLifecycleTest.applet(self, scenario, {"fetchDelay": 0})

    @unittest.skipUnless(Path(QML).is_file() and PLUGIN.is_file(), "needs built native plugin and Qt QML")
    @fixes("da77fdc")
    def test_generated_natural_polls_follow_completion_across_backends(self):
        import test_sterna_main as main_fixture

        specs, seed = [], 2961035621
        for i in range(4):
            seed = (seed * 1664525 + 1013904223) & 0xFFFFFFFF
            specs.append({"path": f"/timed-backend-{seed}", "interval": 150 + seed % 60,
                          "delay": (45 + seed % 45) / 1000})
        scenario = r"""
                var specs = TIMING_INPUTS
                if (fixture.stage === 0) {
                    if (fixture.freshFetches < 1 || app.cacheRestoring || app.loading) return
                    fixture.tip = Qt.createQmlObject('import QtQuick\nQtObject { property bool armed: false; property double completed: 0; property int interval: 0; property int index: 0; property int checks: 0 }', fixture)
                    app.loadingChanged.connect(function() {
                        if (!fixture.tip.armed) return
                        try {
                            if (!app.loading) {
                                fixture.tip.completed = app.fetchKind === "fresh" ? Date.now() : 0
                            } else if (fixture.tip.completed) {
                                var gap = Date.now() - fixture.tip.completed
                                check(gap >= fixture.tip.interval - 5,
                                    "natural poll starts after completion plus its interval, not an earlier tick: " + gap)
                                fixture.tip.checks++
                                fixture.tip.completed = 0
                            }
                        } catch (error) { console.error("FAIL " + error.message); Qt.exit(1) }
                    })
                    fixture.stage = 10
                }
                if (app.cacheRestoring || app.loading) return
                if (fixture.stage === 10) {
                    fixture.tip.armed = false
                    fixture.controlFinished = false
                    var spec = specs[fixture.tip.index]
                    var path = app.scriptPath.replace(/sterna_fetch.py$/, "scenario.json")
                    controlRunner.run("printf '%s' " + JSON.stringify(JSON.stringify({ fetchDelay: spec.delay }))
                        + " > " + JSON.stringify(path))
                    fixture.stage = 11
                } else if (fixture.stage === 11) {
                    if (!fixture.controlFinished) return
                    var spec = specs[fixture.tip.index]
                    fixture.tip.interval = spec.interval
                    fixture.tip.completed = 0
                    app.refreshMs = spec.interval
                    fixture.since = fixture.freshFetches
                    Plasmoid.configuration.cliPath = spec.path
                    fixture.tip.armed = true
                    fixture.stage = 12
                } else if (fixture.stage === 12) {
                    if (fixture.freshFetches - fixture.since < 3) return
                    check(app.snapshot.cliVersion === specs[fixture.tip.index].path,
                        "every timed scope adopts only its own backend result")
                    fixture.tip.armed = false
                    if (++fixture.tip.index === specs.length) {
                        check(fixture.tip.checks >= 8, "each backend made two natural polls")
                        console.log("PASS actual main completion-anchored batch seed=2961035621")
                        Qt.exit(0)
                    }
                    fixture.stage = 10
                }
        """.replace("TIMING_INPUTS", json.dumps(specs))
        main_fixture.MainLifecycleTest.applet(self, scenario, {"fetchDelay": 0})

    @unittest.skipUnless(Path(QML).is_file() and PLUGIN.is_file(), "needs built native plugin and Qt QML")
    @fixes("da77fdc")
    def test_generated_shared_cache_never_revives_another_backend_scope(self):
        import test_sterna_main as main_fixture

        seed, cases, snapshots = 4076197412, [], {}
        for i in range(5):
            seed = (seed * 1664525 + 1013904223) & 0xFFFFFFFF
            path = "/backend-a" if i == 0 else f"/scoped-backend-{seed}"
            scope = f"{seed:064x}"
            version = f"{i}.{seed % 999}.1"
            usage = 1 + seed % 79
            row = {"providers": [{"id": "codex", "ok": True, "sourceScope": scope,
                                   "primary": {"usedPercent": usage}}],
                   "forecast": {"ok": True, "signal": {"deadlineAt": "2099-01-01T12:00:00Z",
                                                       "percent": seed % 101}},
                   "cliVersion": version, "codexRotation": {"mode": "FILL", "operatingMode": "auto"}}
            shared = {"providers": row["providers"], "cacheOnly": True, "sharedCache": True,
                      "forecast": None, "cliVersion": None, "codexRotation": None}
            snapshots[path] = [row] if i == 0 else [shared, row]
            cases.append({"path": path, "scope": scope, "version": version, "usage": usage})
        scenario = r"""
                if (fixture.freshFetches < 1 || app.cacheRestoring || app.loading) return
                var cases = SCOPE_INPUTS
                var index = Math.floor((fixture.stage + 1) / 2)
                var expected = cases[index]
                check(app.snapshot.providers[0].sourceScope === expected.scope
                    && app.snapshot.providers[0].primary.usedPercent === expected.usage,
                    "replacement response has its generated credential scope and usage")
                if (fixture.stage % 2 === 1) {
                    check(app.snapshot.sharedCache === true && app.snapshot.cliVersion === null
                        && app.snapshot.forecast === null && app.snapshot.codexRotation === null,
                        "shared cache cannot revive metadata from the retired backend generation")
                    fixture.stage++
                    app.refresh(true)
                } else {
                    check(app.snapshot.cliVersion === expected.version && app.snapshot.forecast
                        && app.snapshot.codexRotation, "fresh metadata belongs to the new scope")
                    if (index === cases.length - 1) {
                        console.log("PASS actual main backend scope batch seed=4076197412")
                        Qt.exit(0)
                        return
                    }
                    fixture.stage++
                    Plasmoid.configuration.cliPath = cases[index + 1].path
                    check(app.snapshot.providers.length === 0 && app.snapshot.cliVersion === null
                        && app.snapshot.forecast === null && app.snapshot.codexRotation === null,
                        "switching scope immediately retires all prior backend metadata")
                }
        """.replace("SCOPE_INPUTS", json.dumps(cases))
        main_fixture.MainLifecycleTest.applet(self, scenario, {
            "fetchDelay": 0.02, "freshSnapshots": snapshots})

    @unittest.skipUnless(Path(QML).is_file() and PLUGIN.is_file(), "needs built native plugin and Qt QML")
    @fixes("329c210")
    def test_generated_disable_cancels_pending_agent_reads(self):
        import test_sterna_main as main_fixture

        agents = [{"provider": "omp", "sessionId": f"cancel-{i}", "cwd": "/workspace/cancel",
                   "state": ["working", "blocked", "idle", "untracked"][i % 4]} for i in range(12)]
        main_fixture.MainLifecycleTest.applet(self, r"""
                if (fixture.stage === 0) {
                    if (fixture.freshFetches < 1 || app.cacheRestoring || app.loading) return
                    Plasmoid.configuration.showAgents = false
                    fixture.stage = 1
                }
                if (fixture.stage % 3 === 1) {
                    check(!app.agentsEnabled && app.agentsRequest === null
                        && app.agentSnapshot.agents.length === 0,
                        "disabled agent view stays empty after the old callback had a chance to run")
                    Plasmoid.configuration.includeUntrackedAgents = fixture.stage % 2 === 0
                    Plasmoid.configuration.showAgents = true
                    fixture.stage++
                } else if (fixture.stage % 3 === 2) {
                    if (app.aggregatorLoading || app.agentsLoading || app.agentSnapshot.agents.length === 0) return
                    var expected = Plasmoid.configuration.includeUntrackedAgents ? 12 : 9
                    check(app.agentSnapshot.agents.length === expected
                        && app.agentSnapshot.counts.total === expected,
                        "reenabling reconstructs current records and counts, honoring the selected untracked policy")
                    app.refreshAgents()
                    check(app.agentsRequest !== null && app.agentsLoading, "a real file read is pending")
                    Plasmoid.configuration.showAgents = false
                    check(app.agentsRequest === null && !app.agentsLoading
                        && app.agentSnapshot.agents.length === 0, "disable aborts and retires the in-flight read")
                    fixture.stage++
                } else if (fixture.stage > 0) {
                    if (fixture.stage >= 24) {
                        console.log("PASS actual main cancellation batch")
                        Qt.exit(0)
                    }
                    fixture.stage++
                }
        """, {"fetchDelay": 0, "agentsJson": {"agents": agents, "history": []},
              "configuration": {"showAgents": True, "showAgentStateDots": False,
                                "agentBlockedBadge": False, "showAgentTopicInPanel": False}})

    @unittest.skipUnless(Path(QML).is_file() and PLUGIN.is_file()
                         and Path("/usr/lib/qt6/qml/org/kde/kcmutils/qmldir").is_file(),
                         "needs built native plugin, Qt QML and KCMUtils")
    @fixes("329c210")
    def test_generated_settings_preserve_arbitrary_saved_values(self):
        with tempfile.TemporaryDirectory(prefix="sterna-settings-properties-") as directory:
            root = Path(directory)
            (root / "ui").mkdir()
            (root / "scripts").mkdir()
            for name in ("configAgents.qml", "configBackend.qml", "Command.js"):
                shutil.copy2(ROOT / "contents/ui" / name, root / "ui" / name)
            (root / "ui/process").symlink_to(PLUGIN.parent, target_is_directory=True)
            (root / "scripts/install_integration.py").write_text("print('isolated settings status')\n")
            module = root / "imports/org/kde/plasma/plasmoid"
            module.mkdir(parents=True)
            (module / "qmldir").write_text(
                "module org.kde.plasma.plasmoid\nsingleton Plasmoid 1.0 Plasmoid.qml\n")
            (module / "Plasmoid.qml").write_text(
                "pragma Singleton\nimport QtQuick\nQtObject { property QtObject configuration: QtObject {"
                "property bool enableUsage: true; signal valueChanged(string key, var value) } }\n")
            (root / "test.qml").write_text(r'''import QtQuick
Item {
    id: fixture
    property var agents: null
    property var restored: null
    property var backend: null
    property int phase: 0
    function check(ok, message) { if (!ok) throw new Error(message) }
    function find(item, name) {
        if (item.objectName === name) return item
        var children = item.children || []
        for (var c = 0; c < children.length; c++) {
            var found = find(children[c], name)
            if (found) return found
        }
        return null
    }
    Timer {
        interval: 10; running: true; repeat: true
        onTriggered: {
            try {
                if (fixture.phase === 0) {
                    var component = Qt.createComponent(Qt.resolvedUrl("ui/configAgents.qml"))
                    agents = component.createObject(fixture, { width: 640, height: 640 })
                    restored = component.createObject(fixture, { width: 640, height: 640 })
                    check(agents && restored, component.errorString())
                    component = Qt.createComponent(Qt.resolvedUrl("ui/configBackend.qml"))
                    backend = component.createObject(fixture, { width: 640, height: 640 })
                    check(backend, component.errorString())
                    fixture.phase = 1
                    return
                }
                if (agents.hookLoading || restored.hookLoading) return
                var seed = 1261584929
                function random(n) { seed = (seed * 1664525 + 1013904223) >>> 0; return seed % n }
                var agentSpin = find(agents, "agentsRefreshSpinBox")
                var widthSpin = find(agents, "agentTopicWidthSpinBox")
                var topic = find(agents, "showAgentTopicCheckBox")
                var usageSpin = find(backend, "usageRefreshSpinBox")
                check(agentSpin && widthSpin && topic && usageSpin, "settings expose editable consumer controls")
                for (var i = 0; i < 40; i++) {
                    var agentSeconds = 2 + random(118), usageSeconds = 10 + random(3590), width = 80 + random(720)
                    agents.cfg_agentsRefreshSeconds = agentSeconds
                    backend.cfg_refreshSeconds = usageSeconds
                    agents.cfg_agentTopicMaxWidth = width
                    agents.cfg_showAgentTopicInPanel = true
                    check(agentSpin.value === agentSeconds && usageSpin.value === usageSeconds
                        && widthSpin.value === width && topic.checked,
                        "arbitrary persisted values survive opening settings, not just old combo choices; seed=" + seed)
                    agentSpin.increase(); agentSpin.valueModified()
                    usageSpin.increase(); usageSpin.valueModified()
                    widthSpin.increase(); widthSpin.valueModified()
                    check(agents.cfg_agentsRefreshSeconds === agentSeconds + 1
                        && backend.cfg_refreshSeconds === usageSeconds + 1
                        && agents.cfg_agentTopicMaxWidth === width + 1,
                        "user edits flow back to the configuration values that Plasma saves")
                    if (i % 2) { topic.toggle(); topic.toggled() }
                    var saved = JSON.parse(JSON.stringify({
                        refresh: agents.cfg_agentsRefreshSeconds, width: agents.cfg_agentTopicMaxWidth,
                        topic: agents.cfg_showAgentTopicInPanel }))
                    restored.cfg_agentsRefreshSeconds = saved.refresh
                    restored.cfg_agentTopicMaxWidth = saved.width
                    restored.cfg_showAgentTopicInPanel = saved.topic
                    check(find(restored, "agentsRefreshSpinBox").value === agentSeconds + 1
                        && find(restored, "agentTopicWidthSpinBox").value === width + 1
                        && find(restored, "showAgentTopicCheckBox").checked === (i % 2 === 0),
                        "saved settings round-trip through fresh page controls")
                }
                console.log("PASS generated settings round trips seed=1261584929")
                Qt.exit(0)
            } catch (error) { console.error("FAIL " + error.message); Qt.exit(1) }
        }
    }
    Timer { interval: 5000; running: true; onTriggered: { console.error("FAIL settings timeout"); Qt.exit(1) } }
}
''')
            env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QML_IMPORT_PATH=str(root / "imports"),
                       QT_FORCE_STDERR_LOGGING="1", QT_LOGGING_TO_CONSOLE="1",
                       QML_XHR_ALLOW_FILE_READ="1", XDG_STATE_HOME=str(root / "state"),
                       HOME=str(root), XDG_CONFIG_HOME=str(root / "config"))
            result = subprocess.run([QML, str(root / "test.qml")], env=env,
                                    capture_output=True, text=True, timeout=8)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("PASS generated settings round trips", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
