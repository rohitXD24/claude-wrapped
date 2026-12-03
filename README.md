# Claude Wrapped

Your year with Claude Code (and Codex, if you use it), told like a music-app year in review: tap-through story slides with music, a **Roast me** mode, a guess-the-cost quiz, how you compare with other developers, and a share card you can post.

![Claude Wrapped slides, with made-up data](media/preview.jpg)

It reads the session history Claude Code and Codex already keep on your computer and builds one HTML page. No account, no API key, no upload. The page holds only numbers and names (models, tools, project folders), never your prompts or code.

**What's in it:**
- days you showed up, sessions, hours and your best streak
- prompts you sent and replies you got
- tokens, and what they'd have cost at API prices (as a quiz)
- how you compare with other developers
- top models, top tools, top projects and the other apps Claude worked in
- manners check: how often you said please and thanks
- how you type: your typical prompt length, favourite first word, how many were questions, and the words you use most (skipped with `--hide-projects`)
- when it got heated: how many times you cursed at Claude, in how many messages (English, Hindi, Spanish, Portuguese, French, German, Italian and Russian, shown censored; it also goes on your summary card), told it to hurry or said sorry
- Claude did your messaging: how many messages Claude sent to real people for you (Slack, Gmail, Discord, WhatsApp…) and whether it swore in them
- your peak hour, favourite day, year in squares and busiest day
- the project you kept coming back to (most separate days, and your longest break from it)
- your longest session and your chattiest chat (most messages back and forth), plus a few awards
- your Claude personality (e.g. *The Night Owl Builder*): a slot-machine wheel spins through all 20 (5 types × 4 moods) and lands on yours
- a summary card with **Share this story**, which saves a 1080×1920 image

## The easy way: ask Claude (or Codex)

Open Claude Code or Codex (terminal, desktop app or IDE) and paste this:

> Install the Claude Wrapped skill from https://github.com/rohitXD24/claude-wrapped and make my Claude Wrapped.

Or give it the file [GET-YOUR-WRAPPED.md](GET-YOUR-WRAPPED.md), which has the full steps to follow.

## Install it yourself

```bash
git clone https://github.com/rohitXD24/claude-wrapped ~/.claude/skills/claude-wrapped
```

Then type `/claude-wrapped` in Claude Code, or just ask for your Claude Wrapped. On Windows the folder is `%USERPROFILE%\.claude\skills\claude-wrapped`.

For Codex, clone it to `~/.codex/skills/claude-wrapped` instead (or anywhere) and ask Codex to run it.

## Or run it without Claude

```bash
python3 scripts/wrapped.py                    # this year
python3 scripts/wrapped.py --all --name Sam   # all time, with your name
python3 scripts/wrapped.py --hide-projects    # leave project names out, for posting publicly
python3 scripts/wrapped.py --no-sound         # no music or sound effects (a much smaller file)
python3 scripts/wrapped.py --no-codex         # Claude Code only (or --no-claude for Codex only)
```

Needs Python 3.8+ and nothing else. Works on macOS, Linux and Windows. It writes `claude-wrapped-<year>.html` in the current folder and opens it.

Controls: tap the right side or → for next, left side or ← for back, hold or Space to pause. Use the 🔥 button for roast mode and 🔊 to mute.

## Notes

- **Claude Code and Codex.** It reads Claude Code's local logs (`~/.claude/projects`) and Codex's (`~/.codex/sessions`, or `$CODEX_HOME`), and merges them into one Wrapped. If you only use Codex, it becomes a Codex Wrapped. Chats on claude.ai, the Claude apps or ChatGPT aren't stored on your computer, so they can't be included.
- **API value is an estimate** from public list prices per model, cache pricing included. Newer OpenAI models without a published price are counted at GPT-5's. It's what the same tokens would cost on the API, not your subscription bill.
- **The developer comparison** uses Anthropic's published Claude Code numbers (about $13 per developer per active day, under $30 for 90%). No finer percentile is claimed.
- **Old months can be missing:** Claude Code deletes old session logs after a while (see `cleanupPeriodDays` in its settings).

## Credits

- **Music and sound effects:** made with [earshot](https://github.com/Leonxlnx/earshot), free to use.
- **Fonts:** [Unbounded](https://github.com/googlefonts/unbounded) and [Rubik](https://github.com/googlefonts/rubik), both under the SIL Open Font License (see `assets/fonts/`), subset and embedded in the page.
- **Look:** follows this year's music-app year-in-review style. Dark grainy cards, blurred heat-map glows that drift, follow your finger and pulse with the music, wide display type, and one glowing accent colour per slide.

Not affiliated with Anthropic or Spotify. MIT licence.
