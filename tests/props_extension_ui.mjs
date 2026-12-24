// Deterministic generated host scenarios. Fake only the process and omp host boundaries.
import assert from "node:assert/strict";
import { mock, onTestFinished, setSystemTime, test } from "bun:test";
let active;
mock.module("node:child_process", () => ({ execFile(file, argv, options, callback) {
    const fixture = active;
    if (file === "omp") {
        const run = { args: argv, input: "" };
        const { error = null, stdout = "", stderr = "" } = fixture.replies[fixture.runs.push(run) - 1];
        Promise.resolve().then(() => callback(error, stdout, stderr));
        return { stdin: { on() {}, end(text) { run.input = text; } } };
    }
    const args = file === "gh" ? argv : argv.slice(argv.findIndex(a => a.endsWith("sterna_waiting.py")) + 1);
    fixture.calls.push({ file, args });
    Promise.resolve().then(() => fixture.answer(file, args)).then(answer => {
        if (answer?.failure) callback(Object.assign(new Error(answer.failure), { killed: answer.killed }), "", answer.failure);
        else callback(null, file === "gh" ? String(answer) : JSON.stringify(answer), "");
    }).catch(error => callback(error, "", error.message));
} }));
mock.module("@oh-my-pi/pi-coding-agent/config/settings", () => ({ settings: {} }));
mock.module("@oh-my-pi/pi-coding-agent/utils/title-settings", () => ({
    cfgTitleGenerator: { get: () => "fork" }, cfgTitleIcons: { get: () => "emoji" },
}));
mock.module("@oh-my-pi/pi-coding-agent/utils/title-generator", () => ({ nerdGlyphsActive: () => false }));
mock.module("@oh-my-pi/pi-coding-agent/utils/title-card", () => ({
    parseCardTitleReply: text => /<title>(.+?)<\/title>/.exec(text)?.[1] ?? null,
    splitCardTitle: text => /^\[[A-Z]+\] /.exec(text),
    parseCardReply: text => text || null,
    formatCardTitle: (card, title) => `${card} ${title}`,
}));
mock.module("@oh-my-pi/pi-utils", () => ({ prompt: { render: template => template } }));
const api = await import(process.env.EXTENSION);
await import(process.env.EXTENSION.replace("waitingfor.ts", "session-title.ts")); // its first load outlasts drain()
const theme = { fg: (_tone, text) => text };
const plain = text => text.replace(/\x1b\[[0-9;:]*m/g, "");
const option = (args, name) => {
    const assigned = args.find(a => a.startsWith(`--${name}=`));
    if (assigned !== undefined) return assigned.slice(name.length + 3);
    const index = args.indexOf(`--${name}`);
    return index < 0 ? undefined : args[index + 1];
};
let seed = 0x519a2c7d;
const random = n => { seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0; return seed % n; };
const drain = async () => { for (let i = 0; i < 160; i++) await Promise.resolve(); };
const word = () => "case" + random(1000000);
const checks = new Set();
function check(name, condition, detail = "") {
    checks.add(name);
    assert.ok(condition, `${name}; seed=${seed}; ${detail}`);
}
function host(options = {}) {
    const f = {
        id: word(), previous: undefined, calls: [], handlers: {}, widgets: {}, timers: new Map(),
        branch: [], sent: [], waits: [], close: { verdict: "safe", text: "safe to close" },
        health: { checked_at: new Date().toISOString() }, idle: true, pending: false, shutdowns: 0,
        select: async () => undefined, editor: async () => "", pinned: true, prompts: [],
        ...options,
    };
    active = f;
    process.env.TERN_PANE = f.pane ?? "";
    f.row = () => ({ session_id: f.id, waits: f.waits, close: f.close, prompts_queued: f.prompts.length,
        composer: { mark: "◷", text: f.title ?? f.id, detail: "", more: 0 } });
    f.view = () => ({ sessions: [f.row()], health: f.health });
    f.answer = async (file, args) => {
        const custom = await f.respond?.(file, args);
        if (custom !== undefined) return custom;
        if (file === "gh") return "owner/repo";
        if (args[0] === "list") return { ok: true, ...f.view() };
        if (args[0] === "card") return { ok: true, card: { ...f.row(), note: f.note ?? word() } };
        if (args[0] === "claim-prompts") return { ok: true, prompts: f.prompts.splice(0), view: f.view() };
        if (args[0] === "add") f.onSave?.();
        return { ok: true, pinned: f.pinned, hidden: f.hidden ?? "close", wait: { id: "saved", condition: { interval_s: 900 } }, view: f.view() };
    };
    const chain = new Proxy(function () {}, { get: () => chain, apply: () => chain });
    api.default({ zod: chain, logger: { debug(error, detail) { f.errors ??= []; f.errors.push(detail); } },
        on(name, fn) { f.handlers[name] = fn; }, registerShortcut() {},
        registerCommand(name, spec) { f.command = spec; }, registerTool(spec) { f.tool = spec; },
        sendUserMessage(text) {
            f.sent.push(text);
            f.onSend?.(text);
            return f.drop ? Promise.reject(Object.assign(new Error("dropped"), { name: "PromptDroppedError" })) : undefined;
        },
    });
    let nextTimer = 1;
    f.ctx = {
        hasUI: true, cwd: process.cwd(), isIdle: () => f.idle, hasPendingMessages: () => f.pending,
        getAsyncJobSnapshot: () => ({ running: f.work ? [1] : [] }),
        ui: { setWidget(name, factory) { f.widgets[name] = factory; }, notify() {},
            select: (...args) => f.select(...args), editor: (...args) => f.editor(...args), confirm: async () => true },
        sessionManager: {
            getSessionId: () => f.id, getHeader: () => ({ continuationOf: f.previous }),
            getBranch: () => f.branch, getSessionFile: () => `${f.id}.jsonl`,
            onPersistenceNotice(fn) { f.notice = fn; if (f.startup) fn(f.startup); return () => {}; },
        },
        setTimeout(fn, ms) { const id = nextTimer++; f.timers.set(id, { fn, ms }); return id; },
        setInterval(fn, ms) { const id = nextTimer++; f.timers.set(id, { fn, ms, repeat: true }); return id; },
        clearTimer(id) { f.timers.delete(id); }, shutdown: async () => { f.shutdowns++; },
    };
    f.fire = async ms => {
        for (const [id, timer] of [...f.timers]) if (timer.ms === ms) {
            if (!timer.repeat) f.timers.delete(id);
            timer.fn();
        }
        await drain();
    };
    f.text = (name = "waitingfor-panel", width = 250) => {
        let component = f.widgets[name]?.(null, theme);
        if (typeof component === "function") component = component();
        const rows = component?.render?.(width) ?? component?.props?.paint?.(width) ?? [];
        return plain(rows.join("\n"));
    };
    f.start = async () => { f.handlers.session_start({}, f.ctx); await f.fire(0); };
    f.line = async text => { await f.command.handler(text, f.ctx); await drain(); };
    f.execute = async params => { const result = await f.tool.execute("t", params, null, null, f.ctx); await drain(); return result; };
    f.end = () => f.handlers.session_shutdown();
    return f;
}

const message = (role, content) => ({ type: "message", message: { role, content } });
async function titleHost(replies = []) {
    const changed = Promise.withResolvers();
    const f = host({ pane: "52", title: "Opening topic", branch: [message("user", "Fix preview redraw")],
        forks: 0, runs: [], replies, writes: [], changed: changed.promise,
    });
    // Keep local TITLE_SYSTEM.md overrides out of the fork decision.
    const root = process.env.XDG_STATE_HOME;
    if (root) {
        f.ctx.cwd = root;
        for (const key of ["HOME", "PI_CODING_AGENT_DIR"]) {
            const previous = process.env[key];
            process.env[key] = root;
            onTestFinished(() => {
                if (previous === undefined) delete process.env[key];
                else process.env[key] = previous;
            });
        }
    }
    onTestFinished(f.end);
    f.ctx.model = { id: "session" };
    f.ctx.models = { resolve: role => role === "@tiny" && replies.length ? { provider: { id: "test" }, id: "small" } : undefined };
    f.ctx.sessionManager.getSessionName = () => f.title;
    f.ctx.sessionManager.setSessionName = async (name, source) => {
        f.writes.push([name, source]);
        f.title = name;
        changed.resolve();
        return true;
    };
    const view = f.view;
    f.request = (seq, overrides = {}, session = f.id) => {
        const request = { seq, at: new Date().toISOString(), pane: 52, pid: process.pid, ...overrides };
        f.view = () => ({ ...view(), rename_requests: { [session]: request } });
        return f.fire(60000);
    };
    // A view starts generation independently. Wait until the model actually has the request.
    f.click = async seq => {
        const started = Promise.withResolvers(), answer = Promise.withResolvers();
        f.ctx.runEphemeralTurn = () => { f.forks++; started.resolve(); return answer.promise; };
        await f.request(seq);
        await started.promise;
        return replyText => answer.resolve({ replyText });
    };
    await f.start();
    return f;
}

test("only the owning pane renames once, keeping a plain title without a card model or a chat message", async () => {
    const f = await titleHost();
    const beat = f.calls.find(c => c.args[0] === "heartbeat");
    assert.ok(option(beat.args, "features").split(",").includes("session-title"));
    const finish = await f.click(1);
    finish("<title>Fix preview redraw</title>");
    await f.changed;
    await f.fire(60000); // same view
    await f.request(2, { pid: process.pid + 1 });
    await f.request(3, { pane: 53 });
    await f.request(4, {}, "another-session");
    const at = new Date();
    setSystemTime(new Date(at.getTime() + 60000));
    try {
        await f.request(5, { at: at.toISOString() }); // after activation, but expired
        await new Promise(setImmediate);
    } finally {
        setSystemTime();
    }
    assert.equal(f.forks, 1);
    assert.deepEqual(f.writes, [["Fix preview redraw", "auto"]]);
    assert.deepEqual(f.runs, []);
    assert.deepEqual(f.sent, []);
});

test("a newer click supersedes an unfinished title, and a manual edit wins while a reply is pending", async () => {
    const f = await titleHost();
    const first = await f.click(1), second = await f.click(2);
    first("<title>Stale first reply</title>");
    await drain(); // the second click must win even before it has changed the title
    second("<title>Repair preview redraw</title>");
    await f.changed;
    const third = await f.click(3);
    f.title = "My chosen title";
    third("<title>Replace manual edit</title>");
    await drain();
    assert.deepEqual(f.writes, [["Repair preview redraw", "auto"]]);
    assert.equal(f.title, "My chosen title");
});

test("a declined fork sends filtered conversation to tiny on stdin and a card call that can't start leaves the plain title", async () => {
    const f = await titleHost([
        { stdout: "Repair preview redraw\nExtra explanation" },
        { error: Object.assign(new Error("spawn omp ENOENT"), { code: "ENOENT" }) },
    ]);
    f.branch = [
        { ...message("user", "omit synthetic"), synthetic: true },
        message("user", "Open the project\n```omit fenced text```" + "x".repeat(200000)),
        message("toolResult", "omit tool output"),
        { type: "message", message: { role: "user", attribution: "agent", content: "omit agent" } },
        message("assistant", [{ type: "text", text: "Reproduced flicker" }, { type: "thinking", text: "omit thinking" }]),
        message("user", "\x1b[34mFix preview redraw\x1b[0m"),
    ];
    const finish = await f.click(1);
    finish("<title/>");
    await f.changed;
    assert.deepEqual(f.runs.map(run => option(run.args, "model")), ["test/small", "test/small"]);
    const prompt = f.runs[0].input;
    assert.ok(!f.runs[0].args.some(arg => arg.includes("Open the project")), "the conversation is in the process list");
    assert.ok(prompt.length < 5000, "the opening request is not capped");
    assert.match(prompt, /<initial_request>\s*Open the project[\s\S]*<\/initial_request>/);
    assert.match(prompt, /<recent_context>[\s\S]*Reproduced flicker[\s\S]*Fix preview redraw/);
    assert.doesNotMatch(prompt, /omit (synthetic|fenced|tool|agent|thinking)|\x1b/);
    assert.equal(f.runs[1].input, "Repair preview redraw");
    assert.equal(f.title, "Repair preview redraw");
    assert.deepEqual(f.sent, []);
});

test("generated extension consumer properties", async () => {
for (let example = 0; example < 40; example++) {
    const label = word(), prompt = word(), date = `2027-${String(1 + random(12)).padStart(2, "0")}-${String(1 + random(28)).padStart(2, "0")}`;
    const hour = 1 + random(12), minute = String(random(60)).padStart(2, "0");
    for (const clock of [`${hour}:${minute}am`, `${hour}.${minute}`, `${hour}pm`]) {
        for (const prefix of ["", "snooze "]) check("unreadable_clocks", !!api.parseWait(`${prefix}${date} ${clock} ${label}`).error);
    }
    const good = api.parseWait(`${date} ${hour}:${minute} ${label}`);
    check("unreadable_clocks", good.args.includes(`--at=${date}T${String(hour).padStart(2, "0")}:${minute}`));
    const every = 1 + random(10000), span = every + 1 + random(10000), count = 1 + random(50);
    for (const item of api.waitCompletions(`every ${every}m for `) ?? []) {
        check("valid_repeat_spans", !api.parseWait(item.value + ` -- ${prompt}`).error, JSON.stringify(item));
    }
    const ends = api.waitCompletions(`every ${every}m for ${span}m `) ?? [];
    check("count_after_span", ends.some(item => item.label === "5 times"));
    check("count_after_span", !(api.waitCompletions(`every ${every}m for ${span}m ${count} times `) ?? []).some(item => item.label === "5 times"));
    for (const order of [`for ${span}m ${count} times`, `${count} times for ${span}m`]) {
        const request = api.parseWait(`every ${every}m ${order} -- ${prompt}`);
        check("count_after_span", request.args.includes(`--times=${count}`) && request.args.includes(`--for=${span}m`));
    }
    check("reserved_gh_diagnostic", /can't start with gh/.test(api.parseWait(`every ${every}m until gh ${label} -- ${prompt}`).error));
    const n = 1 + random(9999), state = ["ready", "review", "merged", "released", "activity"][random(5)];
    const note = `${state} owner/repo ${label}`;
    const parsed = api.parseWait(`gh pr ${n} ${state} -- ${note} -- ${prompt}`);
    check("gh_argument_boundary", parsed.pr === String(n) && parsed.args.includes(`--note=${note}`) && parsed.args.includes(`--prompt=${prompt}`));
    const healthError = "a".repeat(100 + random(20)) + "🧪".repeat(30 + random(80)) + `\n  ${label}\ttrace`;
    const normalized = [...healthError.replace(/\s+/g, " ").trim()];
    const expected = normalized.length > 120 ? normalized.slice(0, 119).join("") + "…" : normalized.join("");
    const now = Date.now(), age = random(900001);
    const warning = api.healthWarning({ checked_at: new Date(now - age).toISOString(), error: healthError, error_kind: "partial" }, now);
    check("health_codepoints", warning === `⚠ Last check: ${expected}`);
    check("health_one_line", !/[\r\n\t]/.test(warning) && [...warning.slice("⚠ Last check: ".length)].length <= 120);
    {
        const f = host({ health: { checked_at: new Date(now - age).toISOString(), error: healthError, error_kind: "partial" } });
        await f.start(); await f.line("list");
        check("health_once", (f.text("waitingfor-health") + f.text()).split("Last check:").length === 2, JSON.stringify({ health: f.text("waitingfor-health"), panel: f.text(), calls: f.calls, errors: f.errors }));
        const width = 25 + random(80);
        await f.line("help");
        const panel = f.widgets["waitingfor-panel"](null, theme);
        const rows = panel.render(width);
        check("render_api", rows.length > 2 && rows.every(row => Bun.stringWidth(row) <= width - 1));
        check("render_api", rows.some(row => row.startsWith("     ")));
        await f.line(`check !echo ${label} -- ${prompt}`);
        check("saved_check_reading", f.text().includes(`Check: echo ${label} · prompt: ${prompt}`));
        f.end();
    }
    {
        const f = host({ waits: [{ id: label, label, state: example % 3 === 2 ? "acting" : "waiting", repeat: example % 3 === 0 ? { every_s: every * 60 } : undefined, outcome: "waiting", retryable: example % 2 === 0, snoozable: example % 3 === 0, ball: example % 4 === 0 ? "on_me" : "elsewhere" }] });
        await f.start();
        let actions;
        f.select = async (title, items) => {
            if (title === "What does this wait for?") return items.find(i => i.label.startsWith("This session's waits")).label;
            if (title === "This session's waits") return items[0].label;
            actions = items; return f.waits[0].snoozable ? "Snooze 1d" : "Back";
        };
        await f.line("");
        const wait = f.waits[0];
        check("wait_menu_actions", actions?.includes("Stop") && actions.includes("Retry") === wait.retryable && actions.includes("Snooze 1d") === wait.snoozable && actions.includes("Seen") === (wait.ball === "on_me"));
        if (wait.snoozable) {
            const snoozed = f.calls.find(c => c.args[0] === "snooze");
            check("snooze_menu_label_action", !!snoozed && option(snoozed.args, "wait") === label && option(snoozed.args, "for") === "1d");
        }
        f.handlers.tool_approval_requested({}, f.ctx); await drain();
        check("repeat_questions", f.calls.some(c => c.args[0] === "event" && option(c.args, "type") === "waiting_input") === (example % 3 !== 1));
        f.end();
    }
    {
        const old = word(), id = word(), reason = ["open-elsewhere", "replaced", "contested"][random(3)];
        const f = host({ id, previous: old, startup: { reason, to: `${id}.jsonl` }, pane: String(1 + random(999)) });
        await f.start();
        const beat = f.calls.find(c => c.args[0] === "heartbeat");
        check("startup_moves", option(beat.args, "moved-from") === old && option(beat.args, "move-reason") === reason);
        f.previous = f.id; f.id = word(); f.notice({ reason: "replaced", to: `${f.id}.jsonl` }); await f.fire(0);
        await f.execute({ action: "stop", wait: label });
        check("follow_moves", option(f.calls.findLast(c => c.args[0] === "stop").args, "session") === f.id);
        const claim = f.calls.findLast(c => c.args[0] === "claim-prompts");
        check("pane_claims", option(claim.args, "session") === f.id && option(claim.args, "pane") === f.pane);
        f.end();
    }
    {
        let releaseList;
        const f = host(); await f.start();
        f.respond = (file, args) => args[0] === "list" && file !== "gh" ? new Promise(resolve => { releaseList = resolve; }) : undefined;
        // Refresh is outstanding while an independent command returns health only.
        const refreshTimer = [...f.timers.values()].find(t => t.ms === 60000); refreshTimer.fn(); await drain();
        f.respond = (file, args) => args[0] === "list" ? { ok: true, view: { health: { error: label } } } : undefined;
        await f.execute({ action: "list" });
        f.title = prompt;
        releaseList({ ok: true, sessions: [f.row()], health: { checked_at: new Date().toISOString() } }); await drain();
        check("refresh_health_race", f.text("waitingfor").includes(prompt) && f.text("waitingfor-health").includes(label));
        f.end();
    }
    {
        const f = host(); await f.start();
        const beats = () => f.calls.filter(c => c.args[0] === "heartbeat").length;
        const baseline = beats();
        for (let i = 0; i < 2 + random(5); i++) { f.prompts.push({ action: word(), text: word() }); await f.fire(0); await f.fire(60000); }
        check("one_settle_heartbeat", beats() === baseline && [...f.timers.values()].filter(t => t.ms === 125000).length === 1);
        await f.fire(125000); check("one_settle_heartbeat", beats() === baseline + 1);
        f.end();
    }
    {
        const f = host({ prompts: [{ action: label, text: prompt }], drop: true }); await f.start();
        check("dropped_prompt", f.sent.join() === prompt && f.calls.some(c => c.args[0] === "ack" && option(c.args, "result") === "failed"));
        f.end();
    }
    {
        const claimed = Date.now() - 10000, landed = example % 2 === 0;
        const f = host({ prompts: [{ action: label, text: prompt, resend_check: true, claimed_at: new Date(claimed).toISOString() }],
            branch: [{ type: "message", message: { role: "user", content: prompt, timestamp: claimed + (landed ? 1 : -1) } }] });
        await f.start(); check("resend_timestamp", f.sent.length === (landed ? 0 : 1)); f.end();
    }
    {
        const instruction = word();
        const f = host({ prompts: [{ action: label, text: instruction, check: true, wait: "saved" }] });
        f.onSend = text => f.branch.push({ type: "message", message: { role: "user", content: text, timestamp: Date.now() } });
        await f.start();
        for (let i = 0; i < 1 + random(15); i++) f.branch.push({ type: "message", message: { role: "user", content: word(), timestamp: Date.now() } });
        if (example % 2) {
            f.previous = f.id; f.id = word(); f.notice({ reason: "replaced", to: `${f.id}.jsonl` }); await f.fire(0);
        }
        await f.execute({ action: "add", kind: "command", argv: ["true"] });
        check("steered_check", f.calls.some(c => c.args[0] === "write-check")); f.end();
    }
    {
        const f = host(); await f.start();
        const kind = ["retry", "compact", "pending", "idle"][example % 4];
        if (kind === "retry") f.handlers.auto_retry_start({}, f.ctx);
        if (kind === "compact") f.handlers.auto_compaction_start({}, f.ctx);
        if (kind === "pending") f.pending = true;
        let offered = false;
        f.select = async (title, items) => {
            if (title === "What does this wait for?") return "When I have time";
            if (title === "How big?") return "M";
            offered = items.some(i => i.label === "Close the session");
            return offered ? "Close the session" : "Keep it open";
        };
        f.editor = async () => label;
        f.pinned = example % 3 !== 0;
        await f.line("");
        check("close_offered_only_idle", offered === (kind === "idle"));
        check("pin_before_close", f.shutdowns === (kind === "idle" && f.pinned ? 1 : 0));
        f.end();
    }
    {
        const f = host(); await f.start();
        f.select = async (title, items) => title === "What does this wait for?" ? "When I have time" : title === "How big?" ? "S" : "Close the session";
        f.editor = async () => label;
        const after = ["pending", "retry", "compact"][example % 3];
        f.onSave = () => {
            if (after === "pending") f.pending = true;
            if (after === "retry") f.handlers.auto_retry_start({}, f.ctx);
            if (after === "compact") f.handlers.auto_compaction_start({}, f.ctx);
        };
        await f.line(""); check("close_rechecks_idle", f.shutdowns === 0 && f.text().includes("Not closed")); f.end();
    }
    {
        const f = host(); await f.start();
        f.onSave = () => { f.pending = true; };
        await f.line(`snooze ${1 + random(100)}m ${label}`);
        check("failed_snooze_rollback", f.shutdowns === 0 && f.calls.some(c => c.args[0] === "stop" && c.args.includes("--wait=saved")) && f.text().includes("Not snoozed"));
        f.end();
    }
    {
        const f = host(); await f.start();
        let releaseEvent, releaseClaim, claimed = false;
        f.select = async (title, items) => title === "What does this wait for?" ? "When I have time" : title === "How big?" ? "S" : "Close the session";
        f.editor = async () => label;
        f.respond = (file, args) => {
            if (args[0] === "event") return new Promise(resolve => { releaseEvent = resolve; });
            if (args[0] === "claim-prompts" && !claimed) { claimed = true; return new Promise(resolve => { releaseClaim = resolve; }); }
        };
        f.waits = [{ id: label, state: "acting" }];
        // Hold turn_finished while Close captures the queue. Its response then appends the claim
        // after that snapshot; awaiting only the old tail would shut down before the send.
        await f.execute({ action: "list" }); f.handlers.agent_end({}, f.ctx); await drain();
        f.onSend = () => { f.idle = false; };
        const closing = f.line(""); await drain();
        check("close_waits_for_claim", !!releaseEvent && !claimed && f.shutdowns === 0);
        releaseEvent({ ok: true, view: { sessions: [{ ...f.row(), prompts_queued: 1 }] } }); await drain();
        check("close_waits_for_claim", !!releaseClaim && f.shutdowns === 0);
        releaseClaim({ ok: true, prompts: [{ action: label, text: prompt }], view: f.view() });
        await closing;
        check("close_waits_for_claim", f.sent.includes(prompt) && f.shutdowns === 0); f.end();
    }
    {
        const f = host(); await f.start();
        f.respond = (file, args) => args[0] === "stop" ? { failure: label, killed: true } : undefined;
        const failure = await f.execute({ action: "stop", wait: prompt }).then(() => "", error => error.message);
        check("timeout_saved_uncertainty", /may have been saved/.test(failure) && /list before retrying/.test(failure));
        f.end();
    }
    {
        const f = host({ waits: [{ id: label, state: "acting" }] }); await f.start();
        let release;
        f.respond = (file, args) => args[0] === "event" ? new Promise(resolve => { release = resolve; }) : undefined;
        f.handlers.agent_end({}, f.ctx); await drain();
        const beats = f.calls.filter(c => c.args[0] === "heartbeat").length;
        await f.fire(300000);
        check("ordered_heartbeat", f.calls.filter(c => c.args[0] === "heartbeat").length === beats);
        release({ ok: true, view: f.view() }); await drain();
        check("ordered_heartbeat", f.calls.filter(c => c.args[0] === "heartbeat").length === beats + 1);
        f.end();
    }
    {
        const f = host(); await f.start();
        const guessed = `owner/${label}`, missing = example % 2 === 0;
        f.respond = (file, args) => file === "gh" && args[2] === guessed
            ? { failure: missing ? "Could not resolve to a Repository" : "connection failed" } : undefined;
        await f.line(`gh release ${guessed} ${prompt}`);
        const saved = f.calls.findLast(c => c.args[0] === "add").args;
        check("release_sentence_disambiguation", option(saved, "repo") === (missing ? "owner/repo" : guessed)
            && option(saved, "note") === (missing ? `${guessed} ${prompt}` : prompt));
        check("release_sentence_disambiguation", f.text().includes(missing ? "stays in the sentence" : guessed));
        f.end();
    }
    {
        const newer = n + 1;
        const messages = [
            { type: "message", message: { role: "assistant", content: `PR #${n}, then https://github.com/owner/repo/pull/${newer}` } },
            ...Array.from({ length: 5 + random(30) }, () => ({ type: "message", message: { role: "user", content: `PR #${n}` } })),
            { type: "message", message: { role: "assistant", content: `docs/setup.md#${n} and long/path/repo#${n}` } },
        ];
        check("latest_assistant_pr", api.lastPr({ sessionManager: { getBranch: () => messages } }) === `https://github.com/owner/repo/pull/${newer}`);
    }
    {
        const f = host({ pane: String(1 + random(1000)) }); await f.start();
        for (const timing of [{}, { in: `${every}m`, at: `${date}T09:00` }]) {
            const failure = await f.execute({ action: "snooze", ...timing }).then(() => "", error => error.message);
            check("snooze_exactly_one_time", /one of them/.test(failure));
        }
        f.hidden = null;
        f.respond = (file, args) => args[0] === "add" ? { ok: true, hidden: null, wait: { id: label }, view: f.view() } : undefined;
        const result = await f.execute({ action: "snooze", in: `${every}m` });
        check("snooze_missing_pane", JSON.parse(result.content[0].text).snooze.includes("action park"));
        f.end();
    }
    {
        const f = host(); await f.start();
        const interval = `${1 + random(8)}d`;
        let prefill;
        f.select = async title => {
            if (title === "What does this wait for?") return "Repeat a prompt";
            if (title === "When does it end?") return "For a while";
            return "Keep it open";
        };
        f.editor = async (title, value) => {
            if (title.startsWith("Repeat every?")) return interval;
            if (title.startsWith("For how long?")) { prefill = value; return value || "10d"; }
            return prompt;
        };
        await f.line("");
        check("repeat_menu_prefill", prefill === "" || !api.parseWait(`every ${interval} for ${prefill} -- ${prompt}`).error);
        check("repeat_menu_prefill", f.calls.some(c => c.args[0] === "add"));
        f.end();
    }
}
console.log(JSON.stringify({ examples: 40, properties: [...checks].sort(), seed: "0x519a2c7d" }));
});
