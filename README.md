<p align="center">
  <img src="docs/sterna.png" alt="Sterna leads the flock home: an ink-wash tern leading three small terns washed in green, red and grey" width="320">
</p>

# Sterna

Sterna puts a compact session switcher beside your [Tern](https://stencil.so/tern)
panes. While one agent works, hover over another to read where it left off.
Click to jump to its pane. The sidebar stays open and shows the new session's
branch, recap and next step.

![Open the sidebar with Ctrl+Alt+E, preview a session, switch projects, then search the dashboard and restore a closed session](docs/tern.gif)

[Install Sterna](#install) · [Session sidebar](#session-sidebar) ·
[Keyboard shortcuts](#keyboard-shortcuts) · [Watch the MP4](docs/tern.mp4)

With the [omp extension](#omp-extension-set-aside-sessions), an agent that
waits on a review, a long job or a rollout no longer needs you watching. Close
the tab and it comes back when the event arrives, or leave it open and it
carries on by itself. [Watch the omp demo](docs/waiting.mp4).

Sterna tracks omp, Claude Code, Codex, OpenCode and pi on Linux, macOS and
Windows. Search running and closed sessions and check provider limits in
Tern's widget bar.

A KDE Plasma 6 widget shows the same agents, history and usage in your panel.
It's optional: use it beside Tern, or on its own if you work in other
terminals. See [KDE Plasma widget](docs/plasma.md).

It started as a Linux port of the macOS
[CodexBar](https://github.com/steipete/CodexBar) menu-bar app, and its
`codexbar` CLI still serves part of the usage data. It is an independent
project, not an official CodexBar module. Until version 2.0 it was called
CodexBar AgentView (`codexbar-agentview`); *Sterna* is the Latin name of the
tern genus.

[What it does](#what-it-does) · [Tern extension](#tern-extension) ·
[Works well with](#works-well-with) · [Update](#update)

## What it does

### Session sidebar

Press `Ctrl+Alt+E` or run **Sterna: Toggle session sidebar**. The sidebar
stays beside your terminal as you switch tabs.

![Codex and omp in Tern, with the focused omp session's wait above the project switcher](docs/tern/sidebar.png)

- **Switch projects.** The lower half groups agents in this Tern window by
  project. The project you last worked in comes first, with its most recent
  session at the top. Click a project to fold it. Hover over a session for
  its recap or last prompt, then click the row to focus its pane.
- **Pick up the thread.** The upper half follows the focused pane. Check
  the Git branch, read the recap and open links from the conversation.
  In omp, hover over the title and click the sparkle to regenerate it
  without touching your draft. This needs the [omp extension](#omp-extension-set-aside-sessions).
- **Handle a wait.** Choose **Set aside…** to leave a note and say what
  you're waiting for. When a row says **On you**, switch to it to see the
  next step. Mark it **Seen**, snooze it or open the full session card.

The footer opens **Usage**, **Agents**, **Waiting** or **History** in the
full dashboard. Use Agents to search beyond the current window.

Hover over the sidebar for the arrow to move it left or right and the
sliders to change transparency, status colors and hover summaries. Drag the
inner edge to resize it, or the divider above Agents to give the recap more
room. Tern remembers the side and both sizes. Press `Ctrl+Alt+E` again or
click **×** to hide it.

### Agents and History

Every coding-agent session on the machine, running or closed, in one list you
drive from the keyboard.

- **Fuzzy search, straight from the keyboard.** `Ctrl+Alt+A` in Tern or
  `Super+A` in Plasma opens the list; just start typing. Words match in any
  order, initials work (`fmh` finds "Fix MCP history"), and the filter reads
  titles, prompts, folders, models and recent messages. `Space` peeks at the
  last messages, `Enter` jumps to the pane or terminal.
- **Focus mode.** `Tab` hides every session idle for over a day, so the list
  shows only the last 24 hours. Working and blocked sessions always stay, and
  typing still searches everything.
- **Everywhere you run agents.** Claude Code, Codex, OpenCode, pi and omp, in
  Tern, another terminal or T3 Code. In Plasma, a jump switches to the right
  desktop and raises the terminal.
- **Who needs you, at a glance.** Tern's widget bar counts working, blocked
  and idle agents.
- **Get it all back.** After a reboot or crash, **Restore all** reopens your
  Tern sessions as tabs and your kitty sessions in their own windows. Closed
  one by mistake? Bring it back from History with one click, or search every
  saved omp and Claude Code session.

[Agents and History](docs/sessions.md) covers fuzzy search, focus mode,
peeking, Teleport, Restore all, older sessions and which terminals and agents
it finds.

### Set sessions aside

Press `Ctrl+Alt+I` in an omp session to see its recap, shared links and
GitHub issues, even if you never set it aside. For a set-aside session,
the card tells you whether you can close the pane or park it. If the agent
is still working, choose **Close when done** to close the pane once it's safe.

- **Set sessions aside without losing why.** Write one sentence about why you
  stopped and say what the session waits for: a pull request, a release, a
  time, a check, a person, or "when I have time". Code watches the wait
  without spending tokens and sends the session its follow-up prompt when it
  fires. Tern reopens the session if you closed it.
- **Ask the agent in plain words.** "Babysit the PR you just opened" or
  "check every morning whether the nightly build passed": its `waitingfor`
  tool picks the wait, the interval, the deadline and the prompt.
- **See what's back on you.** The Waiting tab (`Ctrl+Alt+W`) groups the
  set-aside sessions by who has the next step, a card over the pane tells you
  what happened while you were away, and the widget bar counts the sessions
  back on you. [tern-awui](https://github.com/materemias/tern-awui) shows the
  same list on your phone.
- **Works in plain omp, best in Tern.** `/wait`, `Ctrl+Alt+B` and the row
  above the composer work in omp in any terminal while Tern runs in the
  background. In Tern the session can also be parked, and shell panes and
  other agents can be set aside too.

[Set sessions aside](docs/waiting.md) explains every use case, what each wait
watches, what happens when one fires, Seen, Stop and Snooze, when a session is
safe to close, and every keyboard shortcut. [Session lifecycle](docs/session-lifecycle.md)
is the technical reference.

### Usage

- **No surprise limits.** Every account's usage in one place, with pace
  ticks and projections that warn you before a limit hits, not after.
- **Several accounts pooled.** Claude and Codex show a row per account and
  combined bars weighted by plan, plus saved resets and omp's account rotation.
- **Whatever you're logged in to.** Usage comes from omp first and the
  `codexbar` CLI for the rest. Settings list only the providers it finds a
  login for, each with a switch, including any extra provider omp reports.

[Usage](docs/usage.md) covers the meters, the providers, where usage comes
from, credentials and Meridian.

## Tern extension

<details>
<summary>Screenshots</summary>

![Tern widget bar: the combined Claude usage ring, the Claude 7d graph, the combined Codex graph, agent counts, sessions back on you and the Claude widget's details](docs/tern/widget-bar.png)

| omp | Claude Code |
| :---: | :---: |
| [![omp and the webhook review](docs/tern/omp.png)](docs/tern/omp.png) | [![Claude Code and the query review](docs/tern/claude.png)](docs/tern/claude.png) |

| Usage | Agents | Waiting | History | Settings |
| :---: | :---: | :---: | :---: | :---: |
| [![Tern usage](docs/tern/usage.png)](docs/tern/usage.png) | [![Tern agents](docs/tern/agents.png)](docs/tern/agents.png) | [![Tern waiting](docs/tern/waiting.png)](docs/tern/waiting.png) | [![Tern history](docs/tern/history.png)](docs/tern/history.png) | [![Tern settings](docs/tern/settings.png)](docs/tern/settings.png) |

</details>

The Tern demo shows the actual omp, Codex and Claude Code interfaces.
The conversations, agent states and account readings are fictional.

### Widget bar (Tern)

Place any of these through palette › **Edit widgets…**; each hides itself
while it has nothing to show, and a click opens the matching dashboard tab.

| Widget | Shows |
| --- | --- |
| Claude usage, Codex usage | 5h and 7d percent, plan-weighted across all your accounts as the combined bars are. The ring and bar show the combined 5h window, the graph its last five hours; hover for each window's reset and every account's 5h and 7d percent |
| Claude weekly usage, Codex weekly usage | The combined 7d window alone; the graph spans the week |
| z.ai, OpenCode Go, OpenRouter, Kilo, TypeSafe usage | Each window's percent, or the balance; the ring, bar and graph show the shortest window |
| Coding agents | Blocked, working and idle agents, in Tern and outside it |
| Back on me | Set-aside sessions whose next step is yours |
| Sessions to restore | Sessions a reboot closed |

Usage widgets carry the provider's logo, take the pace colours of the Usage
tab and offer ring, graph, bar and text styles. Graphs draw from the readings
the helpers keep: a week of them, the last day as polled and older ones one per
30 minutes. A graph needs readings from every pooled account and stays empty
while one has none; until a week has been recorded it spans what there is. The
focused pane's set-aside status stays in the **Plugin segments** widget.

### Tern specifics

The dashboard opens to the right of your rightmost pane and closes when you
focus anything else, putting the layout back as it was. Palette commands
`Sterna: Agents`, `Usage`, `Waiting`, `History`, `Settings`,
`Set aside…` and `Install omp extension` cover what the
keys do not. Settings, also at the right of the dashboard's status bar,
opens over the dashboard as a dialog in the style of Tern's and omp's own
settings, with search; **Include non-Tern agents** (off by default)
adds kitty, VS Code and other hosts. Desktop notifications and the panel are
Plasma-only.

**Set aside…** opens the omp wait menu in omp sessions and Tern's picker
in ordinary panes.

## Works well with

These are separate projects for omp and Tern, and none needs setup on
Sterna's side. Settings → **About**, in Tern and in the Plasma widget, shows
which of them this machine has installed, with a link to each one's install
steps or, once installed, its project page.

- **[tern-awui](https://github.com/materemias/tern-awui).** A web app on your
  phone or in a browser for the omp sessions running in Tern, over Tailscale.
  It shows Sterna's Waiting list: snooze a session, mark it seen or stop a
  wait from the phone, and get a push notification when one is back on you.
  See its [Install](https://github.com/materemias/tern-awui#install) section.
- **[omp-stretch](https://github.com/materemias/omp-stretch).** omp's replies
  arrive as their gist, and a click opens the detail in place. Sterna's
  peeks and the reply excerpt of a finished wait show that gist too, not the
  raw `{{…|…}}` markup.

  ```sh
  omp plugin marketplace add materemias/omp-stretch
  omp plugin install omp-stretch@omp-stretch
  tern plugin link ~/.omp/plugins/node_modules/omp-stretch/tern-plugin
  ```

- **[tern-focus-widen](https://github.com/materemias/tern-focus-widen).** In a
  tab with four or more columns, the focused one widens and the others step
  aside. Sterna's dashboard column keeps its width.

  ```sh
  tern plugin install github.com/materemias/tern-focus-widen
  ```

- **[omp-compact](https://github.com/arksdev/omp-compact).** Folds omp's tool
  log to one line per action and keeps the verified file and Git changes.
  With omp-stretch as well, the tools fold and the reply opens at its gist, so
  a long run reads in a few lines. Turn on omp's Extension Transcript
  Presenters setting for it.

  ```sh
  omp plugin marketplace add arksdev/omp-compact
  omp plugin install omp-compact@arksdev
  ```

omp loads plugins at start, so run `/restart` in sessions that were already
open.

## Requirements

The Tern extension and the omp extension run on Linux, macOS and Windows. The
Plasma widget needs Linux and KDE Plasma 6. The `codexbar` CLI has no Windows
build, so there usage comes from omp and Meridian only, or you turn it off.

| Requirement | Tern | Plasma | Enables |
| --- | :---: | :---: | --- |
| [Tern](https://stencil.so/tern) 1.0.3 or later | Required | | The dashboard, the [sidebar](#session-sidebar) and the widgets |
| Python 3.10+ | Required | Required | The shared helpers |
| [omp](https://github.com/can1357/oh-my-pi) 19.2.1 or later | Optional | Optional | Usage for Claude, Codex, z.ai and OpenCode Go (see [where usage comes from](docs/usage.md#where-usage-comes-from)); `/wait`, the agent's `waitingfor` tool, the row above the composer and prompt delivery for set-aside sessions |
| [`gh`](https://cli.github.com), logged in | Optional | Optional | Pull request and release waits |
| [`codexbar`](https://github.com/steipete/CodexBar) CLI | Optional | Optional | Usage for OpenRouter, Kilo and TypeSafe, and for the rest when omp has no reading. You can turn usage off; Agents, History and Waiting work without it |
| [Meridian](https://github.com/rynfar/meridian) | Optional | Optional | Claude accounts and ChatGPT seats read from its usage poll |
| kitty | Optional | Optional | Launch and Restore all for kitty sessions; with Tern, Teleport to Tern |
| kitty remote control | Optional | Optional | Exact focus of kitty windows |
| KDE Plasma 6 and its build tools | | Required | The widget; see [its requirements](docs/plasma.md#requirements) |

## Install

### With a coding agent

Paste this prompt into an agent (omp, Claude Code, Codex, …) running on the
machine where Tern runs:

```text
Install Sterna (https://github.com/materemias/sterna) on this machine.

1. Read its README, especially Requirements and Install.
2. Check the requirements for what I use (Tern, omp, KDE Plasma) and tell me what is
   missing instead of working around it.
3. Clone it to ~/code/sterna (ask me if I want a different place). The
   Tern extension runs from the checkout, so it stays there.
4. From the checkout, run `tern plugin link tern`. Ask me which widgets I want
   before changing Tern's widget bar: `tern ctl widgets set` replaces it.
5. If omp is installed, run `python3 contents/scripts/install_integration.py --omp-extension`
   (`py -3` instead of `python3` on Windows).
6. On Linux with KDE Plasma 6, ask whether I want the Plasma widget. If I do, build and
   install it as docs/plasma.md says, and tell me which steps are mine.

At the end, remind me to run /restart in omp sessions that were already running.
Then ask whether I also want tern-awui, omp-stretch or omp-compact
(the "Works well with" section) and install the ones I pick, following their READMEs.
```

### Tern extension install

Clone the repository and link the extension:

```sh
git clone https://github.com/materemias/sterna
cd sterna
tern plugin link tern
```

Keep the checkout in place while the extension is linked; it runs its helpers
from there.

Press `Ctrl+Alt+E` to open the [session sidebar](#session-sidebar).

Then place its widgets: palette › **Edit widgets…**, or for example
`tern ctl widgets set sterna/claude@ring sterna/codex@ring sterna/agents sterna/on-me spacer status`
from a Tern pane, which replaces the whole bar.

On macOS:

- Install Tern, Python 3.10+ and the CodexBar CLI, then link as above.
- The extension finds Python and `codexbar` in both Homebrew prefixes, even
  when Tern starts from Finder with a short `PATH`.
- Claude usage needs the unlocked desktop session, because the CLI reads
  Claude's token from the login Keychain.
- Restores open on the current desktop.

On Windows:

- Install Tern and Python 3.10+ from python.org (the `py` launcher), then
  link as above. Tern and the omp extension start the helpers with `py -3`,
  else `python`; the Microsoft Store `python3` alias is never used.
- State lives in `%LOCALAPPDATA%\sterna`.
- Agents lists only sessions running in Tern panes. omp sessions are matched
  exactly once the omp extension reports them, Claude Code through its session
  file; a new Codex session shows but isn't matched exactly.
- Resume and Launch open the session's folder in `powershell -NoExit`.
- A typed check (`/wait check ! …`) runs in Windows PowerShell and passes when
  the line exits 0, so end it with `if (…) { exit 0 } else { exit 1 }`. A
  check the agent writes as an argv list runs `.exe` programs only.
- Kitty, Teleport and Restore into kitty don't exist there.

When the Tern window is on another machine than the sessions, such as a Windows
window attached to WSL:

- Link the extension on both machines. Tern loads the window half only from the
  machine the window is on.
- Clicking omp's status row there opens the host's dashboard on Waiting, or
  focuses it if already open. Session cards and the dashboard buttons that
  change the layout need a window on the machine Sterna runs on.

### omp extension (set-aside sessions)

The extension gives omp the `/wait` command and the `waitingfor` agent tool,
draws the row above the composer and delivers wait prompts. It also regenerates
titles from the sidebar using omp's title settings and any `TITLE_SYSTEM.md`
override. Run the Tern palette command `Sterna: Install omp extension`, or from the
checkout:

```sh
python3 contents/scripts/install_integration.py --omp-extension
```

The Plasma package includes the omp extension. The installer links
`~/.omp/agent/extensions/sterna-waitingfor.ts` (under
`$PI_CODING_AGENT_DIR` or `$OMP_AGENT_DIR` when set) to the installed package
or checkout it runs from; on Windows, where a link needs Developer Mode, it
writes a one-line loader file there instead. Keep that source in place. omp
loads extensions at start, so run `/restart` in sessions that were already
open. `--omp-extension --uninstall` removes the link or loader. What it does:
[Session lifecycle](docs/session-lifecycle.md).

### Plasma widget (optional)

Skip this unless you want usage and agents in a KDE panel too. Build and
install it as [KDE Plasma widget › Install](docs/plasma.md#install) says.

## Keyboard shortcuts

| Key | Action | Where |
| --- | --- | --- |
| `Super+A` | Open the popup on Agents | Plasma |
| `Ctrl+Alt+E` | Show or hide the session sidebar | Tern |
| `Ctrl+Alt+A` | Open the dashboard on Agents, every live session; pressed again on the focused Agents tab, close it | Tern |
| `Ctrl+Alt+P` | Open the dashboard on Usage, every account's limits; pressed again on the focused Usage tab, close it. With usage tracking off, a toast says so | Tern |
| `Ctrl+Alt+W` | Open the dashboard on Waiting, the sessions set aside; pressed again on the focused Waiting tab, close it | Tern |
| `Ctrl+Alt+H` | Open the dashboard on History, closed sessions to launch again; pressed again on the focused History tab, close it | Tern |
| `Ctrl+Alt+B` | Set the focused session aside (in omp outside Tern too) | Tern, omp |
| `Ctrl+Alt+I` | Show the focused session's card, focused so its buttons answer; on a card that opened by itself, focus it; on a focused card, hide it (in omp outside Tern: its details above the composer) | Tern, omp |
| `←` / `→` | Switch tabs | Both |
| `↑` / `↓` | Select a row on Agents, Waiting or History | Both |
| `Space` | Peek at the selected session; while filtering, types a space | Both |
| `Enter` | Agents: jump to the session. History: launch it. Waiting: open or resume it | Both |
| `Shift+Enter` | Agents and Waiting: open the selected session's card | Tern |
| `Tab` | Hide or show sessions idle for over a day | Both |
| `Delete` | Dismiss the selected History row; Waiting: Seen, you've read what's on you | Tern |
| `F2` | Waiting: edit what the selected session waits for, in your words | Tern |
| `+` | Waiting: push the selected wait that's on you by a day | Tern |
| `F4` | Waiting: snooze the selected session; it comes back by itself | Tern |
| `R` | Refresh (Usage tab) | Both |
| Typing | Filter Agents, Waiting and History | Both |
| `Esc` | Clear the filter, keeping the selected session, then close | Both |

KDE binds `Ctrl+Alt+A` to Activate Window Demanding Attention. Clear it in
System Settings → Shortcuts → KWin, or Tern never sees the key.

[Set sessions aside](docs/waiting.md#keyboard-shortcuts) lists the waiting
keys by place: anywhere in Tern, in omp, and on the Waiting tab.

## Settings

Each interface keeps its own settings. Right-click the widget → **Configure
Sterna**, or run `Sterna: Settings` in Tern. Usage
warnings are on by default and waiting-for-input alerts off.

## Update

The Tern extension asks GitHub for the latest release once a day. The request
names no user and sends nothing else, and every Tern daemon on the machine
shares one answer. When that answer names a newer release whose tag isn't in
the checkout yet, the same check runs `git fetch --tags origin` once, without
prompting for a key or password, to tell whether the checkout can move to it.
The dashboard footer then shows `1.1.0 available` beside Settings, and the omp
extension says so once, in the first session that starts after the check.
Turning off Settings › General › **Check for updates** stops both and deletes
the saved answer.

Settings › About also has an **Updates** list, in Tern and in the Plasma
widget. It covers every part of the setup this machine has: the Tern plugin's
checkout, the Plasma widget, the omp extension and the companion projects
under [Works well with](#works-well-with), each asked about once a day in the
same anonymous way. Each row shows the installed
version and whether a newer release is out. An out-of-date row says what to do
and has the command to copy. The Plasma widget also counts as out of date when
the checkout it was built from is newer than the installed widget, as it is
after Tern's Update moved that checkout. The omp extension runs from the
Tern checkout or the Plasma package it links to, so it updates with that one,
and open omp sessions need `/restart` to load it. The Plasma widget runs the
same check when you open its About page, unless you untick **Check for
updates** there.

Settings › About › Version has **Update to 1.1.0**. It runs
`git merge --ff-only v1.1.0` in the checkout and reloads the plugin, so run
`/restart` in omp sessions that were already open. It refuses when the
checkout has uncommitted changes, HEAD is detached, or your branch has commits
the release doesn't; the button then copies the command to run yourself. It
never stashes, resets or discards anything, and it leaves the Plasma widget
alone. The dashboard stays open over the reload, so closing it afterwards
leaves the panes as they are instead of restoring the layout from before it
opened.

To update by hand, close any open dashboard first so it can restore your layout:

```sh
git pull
tern plugin reload
```

If you're upgrading from 2.0.1 or earlier, update Tern to 1.0.3 first: older
versions can't load Sterna.

Plasma widget: see [KDE Plasma widget › Update](docs/plasma.md#update).

<details>
<summary>Upgrading from CodexBar AgentView</summary>

The project, the Tern plugin ID, the Plasma widget ID, the URL handler and the
helper scripts are named Sterna now. Sessions, history, waits and the usage
cache move from `~/.local/state/codexbar-agentview/` to `~/.local/state/sterna/`
the first time a helper runs, and the old path stays as a link to the new one;
`~/.codexbar/config.json` stays where it is.

A linked checkout relinks itself: after `git pull` (or the in-app update),
Tern loads the plugin as `sterna`, which renames its link, moves your widget
bar entries to the new ID and copies the old settings on first start. The
dashboard pane you updated from closes; reopen it with `Ctrl+Alt+P`. Reinstall
the omp extension, which replaces its old
`codexbar-waitingfor.ts` entry, and `/restart` long-running omp sessions:

```sh
git pull
python3 contents/scripts/install_integration.py --omp-extension
```

An installed copy (`tern plugin install`) can't update itself across the
rename; replace it, or both copies run:

```sh
tern plugin remove codexbar-agentview
tern plugin install github.com/materemias/sterna/tern
```

For the Plasma widget, see
[Upgrading from CodexBar AgentView](docs/plasma.md#upgrading-from-codexbar-agentview).

</details>

## Uninstall

```sh
tern plugin unlink sterna
python3 contents/scripts/install_integration.py --omp-extension --uninstall
```

For the Plasma widget, see [KDE Plasma widget › Uninstall](docs/plasma.md#uninstall).

## Development

Install Hypothesis for the generated regression tests (`python -m pip install hypothesis tzdata`,
or `python-hypothesis` on Arch, which already has the system timezone database).

Build and test with `cmake -S . -B build -DSTERNA_BUILD_TESTS=ON`,
`cmake --build build` and `ctest --test-dir build`, and run the Python tests
with `python tests/run.py` (parallel, slowest tests first; `-j N` sets the
workers, `--durations N` lists the slowest, names narrow it).

The Tern captures use a private daemon and a scratch home. The main demo
and screenshots need Linux, Bubblewrap and the `tern`, `omp`, `codex` and
`claude` binaries on `PATH`. Each client resumes a fictional transcript
without network access. The Waiting demo uses omp with a local scripted model.

```sh
uv run film/take_kde.py && uv run film/compose.py kde
headless-gui -- uv run film/take_tern.py && uv run film/compose.py tern
headless-gui -- uv run film/take_waiting.py && uv run film/compose.py waiting
headless-gui -- uv run film/shoot_tern.py
```

## License

MIT. See [`LICENSE`](LICENSE). Provider logos under `contents/icons/` are
trademarks of their owners, used only to identify them. See
[`NOTICE`](NOTICE).
