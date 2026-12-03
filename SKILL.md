---
name: claude-wrapped
description: Make a Spotify Wrapped-style year in review of the user's Claude Code usage from their local Claude Code and Codex session history - active days, prompts, tokens, API-price value, top models, tools, projects and connected apps, peak hour, busiest day, longest session, streak and a "Claude personality" - as a tap-through story page with a downloadable share card. Use when the user types /claude-wrapped or asks for their Claude Wrapped, Claude Code Wrapped, Codex Wrapped, year in review, usage recap or stats.
---

# Claude Wrapped

Turns the session logs Claude Code keeps on this machine (`~/.claude/projects/**/*.jsonl`), plus Codex's if present (`~/.codex/sessions/**/*.jsonl`), into one self-contained HTML page: about 19 full-screen story slides (tap or arrow keys, hold to pause) with music and sound effects, a **Roast me** mode (a punchline from the user's own numbers on every slide, 8-bit music, a rimshot), a guess-the-cost quiz, a comparison with Anthropic's published per-developer cost benchmark, and a summary card with **Save image** (1080×1920 PNG).

Nothing leaves the machine. The page holds only counts, dates, model names, tool names, project folder names and session titles, never prompts, replies or code.

## Run it

```bash
python3 "<this skill's folder>/scripts/wrapped.py" --out "<where the user wants it>/claude-wrapped-<year>.html"
```

The script needs only Python 3.8+ (standard library), reads a year in a few seconds, prints a one-line summary and opens the page in the default browser.

Options:

| Flag | Use |
|---|---|
| `--year 2025` | a different year (default: this year) |
| `--all` | every session ever |
| `--name "Sam"` | put a name on the cards; ask the user for it, or use the name you already know |
| `--hide-projects` | leave project names, session titles and most-used words out, for a version the user will post publicly |
| `--alias old="New Name"` | merge a project that was renamed (repeatable) |
| `--json` | also print the stats as JSON |
| `--no-sound` | leave the music and sound effects out (a much smaller file) |
| `--no-open` | don't open the browser |
| `--no-codex` / `--no-claude` | leave Codex or Claude Code history out |
| `--codex-root DIR` | a Codex sessions folder other than `~/.codex/sessions` |

## Steps

1. Ask nothing unless needed. Default to this year and the user's name if you know it. Save the page in the current project folder, or the folder the user names.
2. Run the script. If it says no sessions were found, try `--all`, or a `--root` pointing at another `.claude/projects` folder.
3. Tell the user, in two or three lines, the headline numbers from the printed summary (active days, prompts, tokens, API value, personality), and where the file is.
4. Open or show the page with whatever this environment offers (a browser pane, a file card, or just the path).
5. If a top project is clearly an old name for another one (both appear in the JSON), rerun with `--alias`.
6. If the user wants to share it publicly, offer `--hide-projects` and remind them the PNG from **Save image** is the easiest thing to post.

## How the numbers are made

- **Prompts**: messages the user typed (tool results and system notes are not counted). **Replies**: unique assistant messages, subagents included.
- **When it got heated**: prompts containing a swear word (English, Hindi, Spanish, Portuguese, French, German, Italian, Russian; shown censored, e.g. f*ck), prompts telling Claude to hurry ("do it fast", "asap", "too slow", "taking so long" – not "fast" describing an animation), and apologies.
- **Claude did your messaging**: tool calls from connected apps that sent a message to a person (Slack, Gmail, Outlook, Discord, Telegram, WhatsApp, iMessage, Teams, LinkedIn, X, YouTube comments…; drafts don't count), by app, and how many of those messages had a swear word.
- **Codex**: one JSONL per session. Prompts are `UserMessage` items (or `user_message` events in older logs), replies are assistant messages, tokens come from per-response usage records (cached input separated out), and tools are counted from the calls inside Codex's `exec` scripts. Helper threads (e.g. its auto-review) count as background work, not your sessions. OpenAI models are priced at list price; unknown newer ones at GPT-5's. If only Codex history exists, the page says Codex instead of Claude and skips the Claude Code cost benchmark.
- **Kept coming back to**: the project worked on across the most separate days (from the files Claude touched, or Codex's working folder), with the longest gap between two of those days. **Chattiest chat**: the session with the most prompts plus main-thread replies; if it is also the longest session, it's folded into the marathon slide.
- **Personality wheel**: two wheels (mood: Night Owl, Early Bird, Weekend Warrior, Daylight; type: Builder, Explorer, Operator, Conductor, Connector) spin and land on the user's personality, so they can see the other 19. **Cursed N times** is the total of curse words found (not just messages) and appears on the heated slide, the summary card and the share image.
- **How you type**: median prompt length in words, longest prompt, how many prompts were questions, the word the prompt opens with most, and the 6 words used most (filler words like the/and/that skipped, a few Spanish, French, German and Hinglish ones too; swear words are masked; URLs ignored). `--hide-projects` leaves the word list out because it can contain project or client names.
- **Tool calls**: each call is counted once by its id (the same call can appear in two log records). **Other apps**: calls through connectors and MCP servers, plus commands that drive After Effects, DaVinci Resolve, Blender or Photoshop from the command line.
- **Hours**: time between messages in each session, with gaps over 10 minutes left out.
- **Tokens / API value**: summed from each reply's usage block and priced with each model's public API list price, cache reads and 5-minute/1-hour cache writes included. It's an estimate of what the same work would cost on the API, not what the user paid on a subscription.
- **Projects**: for every file Claude read or wrote, the first folder (walking down from the home folder) that looks like a project: a git repo, `package.json`, `SKILL.md`, an `.aep`/`.blend`/`.xcodeproj`, and so on. Writes count three times as much as reads.
- **Personality**: the largest share of tool calls (writing files, reading/research, running commands, running agents, other apps) plus a time-of-day modifier (Night Owl, Early Bird, Weekend Warrior).

- **You vs. other developers**: API-price value per active day against Anthropic's Claude Code docs (enterprise deployments: about $13 per developer per active day, under $30 for 90%). No finer percentile is claimed, because no public distribution exists.

The page design lives in `assets/template.html` (the script injects the stats where it says `/*__WRAPPED_DATA__*/null`, and the sounds in `assets/sounds/` where it says `/*__WRAPPED_SOUNDS__*/null`). The sounds were made with earshot and are free to use. The fonts (Unbounded, Rubik; SIL OFL) live in `assets/fonts/` and are injected where it says `/*__WRAPPED_FONTS__*/`. Sound starts on the first tap, as browsers require.
