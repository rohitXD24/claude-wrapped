# Get your Claude Wrapped

**For the person:** give this file to Claude Code or Codex (drag it in, or paste it), and say "do this". It works in their terminal apps, desktop apps and IDE extensions, and it covers your history from both. It does not work in a normal claude.ai or ChatGPT chat, because those can't see the history files on your computer.

---

**For the agent (Claude or Codex):** please install the Claude Wrapped skill and make the user's Wrapped. It's a Spotify Wrapped-style year in review built from their local Claude Code and Codex history. Everything stays on their computer.

1. **Install or update the skill.**
   - Use `~/.claude/skills/claude-wrapped` if you are Claude Code, or `~/.codex/skills/claude-wrapped` if you are Codex. Below, `<folder>` means that path.
   - If the folder doesn't exist, run:
     `git clone https://github.com/rohitXD24/claude-wrapped <folder>`
   - If it exists, run `git -C <folder> pull`.
   - On Windows, `~` is `%USERPROFILE%`.
   - If git isn't available, download https://github.com/rohitXD24/claude-wrapped/archive/refs/heads/main.zip and unzip it to that folder.
2. **Check Python.** It needs Python 3.8 or newer (`python3 --version`, or `python --version` on Windows) and nothing else.
3. **Ask the user one question:** what name to show on the cards (or none). Don't ask anything else.
4. **Run it**, saving the page to their Desktop or current folder:
   `python3 <folder>/scripts/wrapped.py --name "<name>" --out ~/Desktop/claude-wrapped.html`
   - It reads both Claude Code (`~/.claude/projects`) and Codex (`~/.codex/sessions`) history automatically.
   - It prints a one-line summary and opens the page in their browser.
   - If it says no sessions were found for this year, run it again with `--all`.
5. **Tell the user**, in two or three lines:
   - the headline numbers from the summary (active days, prompts, tokens, API value, personality)
   - where the file is
   - the controls: tap or arrow keys to move, hold to pause, the 🔥 button for roast mode, sound on
6. **If they want to post it publicly,** offer to rerun it with `--hide-projects` (this leaves project names, session titles and most-used words out). Remind them that **Share this story** on the last slide saves a 1080×1920 image, which is the easiest thing to post.

7. **Keep it private.** The page and every number in it belong to the user.
   - Don't upload, post, email or message the page, the image or any of its numbers anywhere, and don't put them in a repository, unless the user clearly asks you to.
   - Don't open or read their session files yourself. The script reads them locally and only counts things.
   - Nothing about their prompts or code goes into the page. If they post it, remind them of `--hide-projects`.

From then on, the user can type `/claude-wrapped` in Claude Code (or ask Codex for their Wrapped) any time to make a fresh one.
