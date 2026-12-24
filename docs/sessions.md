# Agents and History

Every coding-agent session on the machine in one list, and every session that
ended in another. Agents (`Ctrl+Alt+A` in Tern, `Super+A` in Plasma) shows what
runs now: find a session by typing, peek at its last messages, and jump to its
pane or terminal. History (`Ctrl+Alt+H`) shows what closed: what a reboot
interrupted, what exited recently, and any older omp or Claude Code session,
each one click from running again.

For a quick switch within the current Tern window, use the
[session sidebar](../README.md#session-sidebar) (`Ctrl+Alt+E`). Hover to
preview a session without leaving your pane. Click to switch. Unlike the
dashboard, the sidebar stays open when you return to the terminal.

![Tern's Agents tab](tern/agents.png)

- [Agents](#agents)
- [History](#history)
- [Supported agent sessions](#supported-agent-sessions)
- [Keys](#keys)

## Agents

Two things make a long list of sessions usable: fuzzy search finds any session
in a few keystrokes, and focus mode keeps the list down to what you worked on
today.

### Fuzzy search

Open Agents and start typing; there is no search field to click. The filter
reads title, prompt, folder, provider, model and recent messages, and every
match is highlighted.

- **Words in any order.** Separate words with spaces: each must match
  somewhere, in any order. `api retry` and `retry api` find the same session.
- **Initials and word starts.** `fmh` finds "Fix MCP history" and `autor` finds
  "Auto-Research", across neighbouring words.
- **Straight to it.** `↑`/`↓` move the selection, `Space` peeks, `Enter` jumps
  to the session, and `Esc` clears the filter but keeps the selected session.

![Filtering Tern's Agents tab by typing](tern/agents-filtered.png)

### Focus mode

`Tab` hides every session idle for over a day, so the list shows what you
touched in the last 24 hours. The eye at the end of Tern's filter field, or the
eye switch in Plasma, does the same.

- **Nothing that needs you disappears.** Working and blocked sessions always
  stay, however long ago they started.
- **Search still finds everything.** While you type, focus mode steps aside and
  the filter searches old sessions too.
- **It sticks.** The choice is saved; when it hides every session, Tern says how
  many and offers to show them.

### More on Agents

- **Live sessions,** grouped by project folder, newest first, with model,
  terminal and time in the current state. Working is a pulsing green dot,
  blocked on your input a red diamond, idle a grey ring.
- **Peek** at the last eight turns, laid out like a chat, and the agent's
  latest recap (omp and Claude Code write them). An
  [omp-stretch](https://github.com/materemias/omp-stretch) reply shows as its
  short forms.

  ![A peek at a session in Tern](tern/agents-conversation.png)

- **Jump to it.** Tern shows the pane, a kitty window or a T3 Code thread. Plasma
  switches desktop and raises the terminal.
- **Teleport to Tern.** Moves an idle kitty session into a new Tern tab.
- **Desktop badges** and a ring on the session in the window you last focused.
- **Who needs you.** Tern's Coding agents widget counts blocked, working and
  idle agents, in Tern and outside it. Plasma alerts when agents wait for
  input (off by default).
- **Idle omp sessions.** With `TYPESAFE_API_KEY` set in Tern, the Agents
  list and session card can flag a decision or unfinished work, such as
  `your call` or `to commit`. [How labels work](session-lifecycle.md#coming-back)
  explains when Sterna sends the last prompt and reply to TypeSafe.

## History

![Tern's History tab](tern/history.png)

- **Interrupted by restart.** Every session that was running before the last
  reboot, in desktop order, until it runs again. **Restore all** brings them
  back one by one: kitty sessions on their saved desktop, Tern sessions as
  tabs. Tern's Sessions to restore widget counts them.
- **Recently closed.** History shows the last 100 sessions that exited by
  default. In Tern, change this under **Settings → Agents → History**
  (10 to 1000). Each session has
  **Launch** and a copyable resume command. omp and Claude Code sessions that
  closed while nothing watched, or before you installed this, come from their
  prompt history (`~/.omp/agent/history.db`, `~/.claude/history.jsonl`) while
  their transcript and folder exist and no process runs them; they launch in
  Tern when it is installed, else kitty. Claude Code deletes transcripts after
  30 days by default (`cleanupPeriodDays`), so older sessions don't come back.
  A dismissed session stays gone until you use it again.
- **Search older sessions** (Tern). Typing searches every exit History keeps,
  not only the ones it shows. **Search all sessions** under the results also
  looks through every saved omp and Claude Code session History doesn't
  keep, by title, folder, id and first and last prompt, and lists the newest
  50 matches under **Older sessions**, each with **Launch**. It skims each
  transcript's ends once and remembers them in `history-index.json`, so later
  searches read only what changed.

Launch and Teleport share a startup guard for each session. A second request
while it starts asks you to retry; the startup reservation lasts up to
60 seconds. A session that is already running cannot be resumed again.

## Supported agent sessions

Claude Code, Codex CLI, OpenCode, pi and omp, found by scanning processes and
reading their session files. No daemon or agent hooks are needed.

Sessions show up in kitty, Tern, Konsole, WezTerm, Alacritty, Ghostty, foot,
GNOME Terminal, Tilix, Yakuake, xterm, tmux, VS Code and T3 Code. A process
whose session cannot be identified is listed as untracked. Some sessions stay
off the list on purpose: Claude Code's agent view tasks, which run under
`claude daemon`, and omp or pi driven by another program (`--mode rpc`/`json`).

Focusing a T3 Code session opens its thread. This needs T3 Code 0.1 or later;
older versions only raise the window.

In Tern, **Include non-Tern agents** (Settings, off by default) adds sessions
running in kitty, VS Code and other hosts.

## Keys

| Key | Action | Where |
| --- | --- | --- |
| `Super+A` | Open the popup on Agents | Plasma |
| `Ctrl+Alt+E` | Toggle the session sidebar | Tern |
| `Ctrl+Alt+A` | Open the dashboard on Agents; pressed again on the focused Agents tab, close it | Tern |
| `Ctrl+Alt+H` | Open the dashboard on History; pressed again on the focused History tab, close it | Tern |
| `↑` / `↓` | Select a row | Both |
| `Space` | Peek at the selected session; while filtering, types a space | Both |
| `Enter` | Agents: jump to the session. History: launch it | Both |
| `Shift+Enter` | Agents: open the selected session's card | Tern |
| `Tab` | Hide or show sessions idle for over a day | Both |
| `Delete` | Dismiss the selected History row | Tern |
| Typing | Filter | Both |
| `Esc` | Clear the filter, keeping the selected session, then close | Both |

The README's [Keyboard shortcuts](../README.md#keyboard-shortcuts) has every
key, including Usage and Waiting.
