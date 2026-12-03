#!/usr/bin/env python3
"""Claude Wrapped: turn your local Claude Code history into a story-style year in review.

Reads ~/.claude/projects/**/*.jsonl (the session logs Claude Code keeps on your machine),
computes stats, and writes one self-contained HTML page. Nothing is uploaded anywhere, and
none of your prompts or code are copied into the page: only counts, dates, model names,
tool names, skill names and project folder names.

Usage:
  python3 wrapped.py                     # this year, writes ./claude-wrapped-<year>.html
  python3 wrapped.py --year 2025
  python3 wrapped.py --all               # every session ever
  python3 wrapped.py --name "Sam" --out ~/Desktop/wrapped.html
  python3 wrapped.py --json              # print the stats as JSON as well
  python3 wrapped.py --hide-projects     # leave project names out (for sharing)
  python3 wrapped.py --alias old_name="New Name"   # merge a project you renamed
"""
import argparse
import base64
import collections
import datetime as dt
import json
import os
import re
import sys
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE.parent / "assets" / "template.html"

# API list prices, USD per million tokens: (input, output, cache read).
# Cache writes are charged at 1.25x input (5-minute) or 2x input (1-hour).
PRICES = [
    ("fable-5-2", (8, 40, 0.20)),
    ("fable-5-1", (10, 50, 0.25)),
    ("fable-5", (10, 50, 1.00)),
    ("opus-5", (4, 20, 0.20)),
    ("sonnet-5", (2, 10, 0.10)),
    ("haiku-5", (0.10, 0.50, 0.01)),
    ("opus-4-8", (5, 25, 0.50)),
    ("opus-4-7", (5, 25, 0.50)),
    ("opus-4-6", (5, 25, 0.50)),
    ("opus-4-5", (5, 25, 0.50)),
    ("opus-4", (15, 75, 1.50)),
    ("sonnet-4", (3, 15, 0.30)),
    ("sonnet", (3, 15, 0.30)),
    ("haiku-4", (1, 5, 0.10)),
    ("haiku", (0.80, 4, 0.08)),
    ("opus", (15, 75, 1.50)),
    # OpenAI models used by Codex (public list prices; unknown newer GPT models fall back to GPT-5's)
    ("gpt-5-nano", (0.05, 0.40, 0.005)),
    ("gpt-5-mini", (0.25, 2, 0.025)),
    ("gpt-4.1", (2, 8, 0.50)),
    ("o4-mini", (1.10, 4.40, 0.275)),
    ("o3", (2, 8, 0.50)),
    ("gpt", (1.25, 10, 0.125)),
    ("codex", (1.25, 10, 0.125)),
]

TOOL_GROUPS = {
    "build": {"Edit", "Write", "MultiEdit", "NotebookEdit", "Apply patch"},
    "explore": {"Read", "Grep", "Glob", "LS", "WebFetch", "WebSearch", "ToolSearch", "Web search", "View image"},
    "run": {"Bash", "BashOutput", "KillShell", "Monitor", "Shell"},
    "delegate": {"Agent", "Task", "Workflow", "SendMessage"},
}

NICE_MCP = {"Claude_Browser": "Claude's browser", "claude-in-chrome": "Chrome", "computer-use": "Your Mac",
            "after-effects": "After Effects", "claude-artifacts": "Artifacts",
            "DaVinci_Resolve": "DaVinci Resolve", "DaVinci_Resolve_Studio": "DaVinci Resolve", "blender": "Blender"}

# Tools that send a message to another person (Slack, email, chat apps, comments). Drafts don't count.
_SEND_VERB = re.compile(r"send|post|reply|forward|schedule", re.I)
_SEND_NOUN = re.compile(r"message|email|mail|\bdm|chat|reply|forward|comment|tweet", re.I)
_NOT_SEND = re.compile(r"draft|file|feedback|user|publishable|status|list|read|get_", re.I)
SEND_APPS = [("slack", "Slack"), ("gmail", "Gmail"), ("outlook", "Outlook"), ("discord", "Discord"), ("telegram", "Telegram"),
             ("whatsapp", "WhatsApp"), ("imessage", "iMessage"), ("teams", "Teams"), ("linkedin", "LinkedIn"),
             ("twitter", "X"), ("tweet", "X"), ("instagram", "Instagram"), ("youtube", "YouTube"), ("vidiq", "YouTube")]


def sent_message(name, inp):
    """If this tool call sent a message to someone, return (app, text); otherwise None."""
    if not name.startswith("mcp__"):
        return None
    short = name.split("__")[-1]
    if not (_SEND_VERB.search(short) and _SEND_NOUN.search(short)) or _NOT_SEND.search(short):
        return None
    low = name.lower()
    app = next((label for key, label in SEND_APPS if key in low), None)
    keys = set(inp) if isinstance(inp, dict) else set()
    if not app:
        app = "Email" if keys & {"subject", "to", "cc", "bcc"} else "Chat"
    text = ""
    if isinstance(inp, dict):
        for k in ("message", "text", "body", "content", "comment", "reply"):
            if isinstance(inp.get(k), str):
                text = inp[k]
                break
    return app, text


# Apps Claude drove by running commands (scripts, osascript), not through a connector. Counted as "other apps" too.
OUTSIDE_APPS = [
    ("After Effects", re.compile(r"osascript[^\n]*(After Effects|DoScriptFile)|\baerender\b|AfterFX", re.I)),
    ("DaVinci Resolve", re.compile(r"DaVinciResolveScript|DaVinci Resolve\.app|fusionscript", re.I)),
    ("Blender", re.compile(r"(^|[\s/;&|])blender\s+(-b|--background|-P|--python)|Blender\.app/Contents/MacOS/Blender", re.I)),
    ("Photoshop", re.compile(r"osascript[^\n]*Photoshop", re.I)),
]

INTERNAL_TOOLS = {"ToolSearch", "TodoWrite", "TaskCreate", "TaskUpdate", "TaskList", "TaskGet", "ExitPlanMode", "EnterPlanMode"}

PROJECT_MARKERS = (
    ".git", "package.json", "pyproject.toml", "Cargo.toml", "go.mod", "SKILL.md",
    "build.gradle", "build.gradle.kts", "settings.gradle", "Package.swift",
    "tauri.conf.json", "Gemfile", "composer.json", "requirements.txt", "index.html",
)
SKIP_PATH_PARTS = ("/tmp/", "/private/", "/.claude/projects/", "/var/folders/", "/node_modules/",
                   "/scratch-workspaces/", "/Library/Application Support/Claude/", "/AppData/")
GENERIC_NAMES = {"src", "app", "lib", "scripts", "assets", "public", "dist", "build", "test", "tests",
                 "components", "pages", "styles", "docs", "Downloads", "Desktop", "Documents", "Sources", "web", "js", "css", "Resources", "res", "main", "java", "kotlin"}


def price_for(model):
    m = (model or "").lower()
    for key, p in PRICES:
        if key in m:
            return p
    return (3, 15, 0.30)


def pretty_model(model):
    low = (model or "").lower()
    if low.startswith("gpt") or low.startswith("codex") or re.match(r"^o\d", low):
        # OpenAI names: gpt-6-luna -> GPT-6 Luna, gpt-5-codex -> GPT-5 Codex, o3 -> o3
        parts = low.split("-")
        if parts[0] == "gpt" and len(parts) > 1:
            head, rest = "GPT-" + parts[1], parts[2:]
        else:
            head, rest = parts[0].capitalize() if parts[0] == "codex" else parts[0], parts[1:]
        return " ".join([head] + [x.capitalize() for x in rest if not re.fullmatch(r"\d{4}|\d{8}", x)])
    m = (model or "").replace("claude-", "")
    m = re.sub(r"-\d{8}$", "", m)
    parts = m.split("-")
    if not parts or not parts[0]:
        return model or "unknown"
    name = parts[0].capitalize()
    ver = ".".join(p for p in parts[1:] if p.isdigit())
    return f"{name} {ver}".strip()


_marker_cache = {}


def project_of(path, root):
    """Name the project a file belongs to.

    Walks DOWN from the home folder and takes the first folder that looks like a project
    (git repo, package.json, .aep, SKILL.md...), so "Dailies/web/js/app.js" counts for "Dailies".
    If nothing on the way is a project (or the folder has since moved), it falls back to the
    session's starting folder: the folder there, or a level or two below it.
    """
    if not path or not isinstance(path, str) or not path.startswith("/"):
        return None
    if any(s in path for s in SKIP_PATH_PARTS):
        return None
    p = Path(path)
    home = Path.home()
    try:
        rel = p.parent.relative_to(home)
    except ValueError:
        return None
    if rel.parts[:2] == (".claude", "skills"):
        return rel.parts[2] if len(rel.parts) > 2 else None
    d = home
    for part in rel.parts[:8]:
        d = d / part
        if part.startswith(".") or part in GENERIC_NAMES:
            continue
        if is_project(d):
            return part
    if root:
        try:
            below = p.parent.relative_to(root).parts
        except ValueError:
            below = None
        if below is not None:
            real = [x for x in below[:3] if x not in GENERIC_NAMES and not x.startswith(".")]
            if real:
                return real[-1]
            name = Path(root).name
            return None if name in GENERIC_NAMES or Path(root) == home else name
    return None


def is_project(d):
    key = str(d)
    if key not in _marker_cache:
        try:
            _marker_cache[key] = any((d / m).exists() for m in PROJECT_MARKERS) or any(
                x.suffix in (".xcodeproj", ".aep", ".blend", ".drp", ".fig") for x in d.iterdir()
            )
        except OSError:
            _marker_cache[key] = False
    return _marker_cache[key]


NOT_TYPED = ("<", "[Request interrupted", "This session is being continued", "Another Claude session",
             "Base directory for this skill", "Caveat:", "Background (from the session", "Task (from the session",
             "The app was quit", "Summary:", "Analysis:")
# Notes the app puts in front of what you type when you paste an image or mention a file.
_ATTACH = re.compile(r"\[Image[^\]]*\]|@\"[^\"]*\"|@\S+/\S+")


_WRAPPERS = re.compile(
    r"<(system-reminder|pasted_content|artifact-view-context|command-[a-z-]+|local-command-[a-z-]+|ide_[a-z_]+)\b[^>]*>.*?</\1>"
    r"|<pasted_content\b[^>]*>.*?(?:</pasted_content>|$)"   # pasted text, even if the closing tag is missing
    r"|<!--.*?-->", re.S)


def clean_typed(text):
    """Drop what the app wraps around your words: reminders, pasted blocks, quoted replies."""
    text = _WRAPPERS.sub(" ", text)
    lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith(">")]
    return "\n".join(lines).strip()


def typed_text(d):
    """The text the person typed in this user record ("" for an image-only prompt), or None when
    the record is not a prompt: tool results, skill text, other sessions, summaries and so on."""
    if d.get("isSidechain") or d.get("isMeta"):
        return None
    c = (d.get("message") or {}).get("content")
    blocks = [{"type": "text", "text": c}] if isinstance(c, str) else (c or [])
    if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in blocks):
        return None
    raw = "\n".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text")
    origin = d.get("origin")
    if isinstance(origin, dict) and origin.get("kind"):
        # Newer logs say who wrote the message: trust that.
        return clean_typed(raw) if origin["kind"] == "human" else None
    # Older logs: tell by the text.
    if not raw.strip() or raw.lstrip().startswith(NOT_TYPED):
        return None
    return clean_typed(raw) or None


PHRASES = {
    "please": r"\bplease\b|\bpls\b|\bplz\b",
    "thanks": r"\bthanks?\b|\bthank you\b|\bthx\b|\bty\b",
    "sorry": r"\bsorry\b",
    "again": r"\btry again\b|\bstill (not|doesn|isn|broken|wrong)|\bnot working\b|\bdoesn'?t work",
    "hype": r"\bperfect\b|\bamazing\b|\bawesome\b|\blove (it|this)\b|\bnice\b|\bgreat\b|\bbeautiful\b|\bwow\b",
    "yes": r"^(yes|yeah|yep|ok|okay|sure|go ahead|do it)\b",
    "no": r"^(no|nope|nah|not now|stop)\b",
    "fix": r"\bfix\b",
    # telling Claude to hurry up (not "fast" describing an animation)
    "hurry": r"\basap\b|\bhurry\b|\bjaldi\b|\b(do|finish|go) (it |this |that |them )?(fast|faster|quick|quickly)\b"
             r"|\b(fast|faster|quick|quickly),? (please|pls|plz)\b|\b(so|too) slow\b|\btaking (so|too|forever|this) long\b"
             r"|\bin half the time\b|\bwhy (is|are) (it|this|you) (so |this )?slow\b|\bget (it |this )?done (fast|quickly|now)\b",
    "swear": None,   # filled from SWEARS below
}
# Swear words, by the root shown (censored) on the page. English plus common Hindi ones.
SWEARS = {
    "fuck": r"f+u+c+k+\w*|\bf[*@#]ck\w*|\bfck\w*|\bfuk\w*|\bfk(ing|in|d)?\b|\bfml\b|\bstfu\b|\bwtaf\b|\bmotherf\w*",
    "wtf": r"\bwtf\b|\bwth\b",
    "shit": r"\bshit(?!ake)\w*|\bbullshit\b|\bsh[*!]t\w*|\bshyt\b",
    "damn": r"\bdamn\w*|\bgoddamn\w*|\bdammit\b",
    "hell": r"\bthe hell\b|\bhell no\b|\bgo to hell\b",
    "crap": r"\bcrap\w*",
    "ffs": r"\bffs\b",
    "bitch": r"\bbitch\w*",
    "ass": r"\bass(hole)?s?\b|\bdumbass\b|\bjackass\b|\bsmartass\b",
    "dick": r"\bdickhead\w*|\bdick move\b|\bprick\b",
    "piss": r"\bpiss(ed|ing|es)?\b",
    "brit": r"\bbollocks\b|\bwanker\w*|\bbloody hell\b|\barse(hole)?\b|\bbugger\b|\bbellend\b",
    # Hindi / Urdu, typed in Latin letters
    "bc": r"\bbhen ?chod\w*|\bbehen ?chod\w*|\bbehn ?chod\w*|\bmadar ?chod\w*|\bmaa? ?chod\w*|\bchutiy\w*|\bchutia\w*|\bbsdk\b|\bbkl\b|\bmkc\b"
          r"|\bgandu\b|\bharami\w*|\bbhosd\w*|\bbhosad\w*|\blavd\w*|\blawd\w*|\bkamin[ae]\b|\btatti\b|\bgaand\b",
    "es": r"\bmierda\b|\bjoder\b|\bputas?\b|\bputo\b|\bcoño\b|\bcabr[oó]n\w*|\bpendej\w*|\bchingad\w*|\bcarajo\b",
    "pt": r"\bporra\b|\bcaralho\b|\bfoda-?se\b|\bfodid[oa]\b",
    "fr": r"\bmerde\b|\bputain\b|\bbordel\b|\bconnard\w*|\bsalaud\b",
    "de": r"\bschei(ß|ss)e\w*|\bverdammt\w*|\barschloch\w*",
    "it": r"\bcazzo\w*|\bvaffanculo\b|\bstronz\w*|\bminchia\b|\bmerda\b",
    "ru": r"\bblyat\w*|\bpizdec\b|бля\w*|сука|пизд\w*|хуй\w*|нахуй|ебать\w*",
}
_SWEAR_RE = {k: re.compile(v, re.I) for k, v in SWEARS.items()}
PHRASES["swear"] = "|".join(f"(?:{v})" for v in SWEARS.values())
_PHRASE_RE = {k: re.compile(v, re.I | re.M) for k, v in PHRASES.items()}
_WORD = re.compile(r"[A-Za-z']+")
_URL = re.compile(r"https?://\S+|www\.\S+")
# Filler words that would top everyone's list. Words like "yes", "just", "make" stay in: they're the fun ones.
_STOP = set("""a about above after again all also am an and any are aren't as at be because been before being below between both but by
can can't cannot could couldn't did didn't do does doesn't doing don't down during each few for from further get got had hadn't has hasn't
have haven't having he her here hers him his how i i'd i'll i'm i've if in into is isn't it it's its let let's me more most my nor not now of
off on once only or other our out over own same she should so some such than that that's the their them then there there's these they this
those through to too under until up us very was wasn't we we're were what what's when where which while who whom why will with won't would
you you'd you're you've your yours yourself claude codex chatgpt one
que de la el en los un una por con para es se lo le les des est pas une pour dans qui der die das und ist nicht ein ich zu den
hai kya ko ki ka se me mein nahi bhi ye yeh toh aur ek kar karo wala hota""".split())
OPENER_SKIP = {"i", "the", "a", "an", "and", "so", "ok", "okay", "hey", "hi", "this", "it"}


def note_prompt(S, text, ts):
    day = ts.date().isoformat()
    S["days"][day] += 1
    S["hours"][ts.hour] += 1
    S["weekdays"][ts.weekday()] += 1
    S["months"][ts.month] += 1
    text = _ATTACH.sub(" ", text).strip()
    if not text or text.startswith("/"):
        return  # only an attachment, or a slash command: no words to count
    words = _WORD.findall(text)
    S["prompt_words"] += len(words)
    for w in _WORD.findall(_URL.sub(" ", text)):
        w = w.lower().strip("'")
        if len(w) >= 3 and w not in _STOP:
            S["words"][w] += 1
    S["prompt_lengths"].append(len(words))
    S["longest_prompt"] = max(S["longest_prompt"], len(words))
    for k, rx in _PHRASE_RE.items():
        if rx.search(text):
            S["phrases"][k] += 1
    for k, rx in _SWEAR_RE.items():
        S["swears"][k] += len(rx.findall(text))
    S["questions"] += text.rstrip().endswith("?")
    S["exclaims"] += text.count("!")
    first = [w.lower() for w in words[:3] if w.lower() not in OPENER_SKIP]
    if first and len(words) > 2:
        S["openers"][first[0]] += 1
    tod = ts.hour * 60 + ts.minute
    if ts.hour < 5:
        if not S["latest"] or tod > S["latest"][0]:
            S["latest"] = (tod, ts)
    elif ts.hour < 12:
        if not S["earliest"] or tod < S["earliest"][0]:
            S["earliest"] = (tod, ts)


def parse_ts(s):
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone()
    except Exception:
        return None


def collect(root, year):
    S = {
        "sessions": {},  # id -> {first,last,msgs,title,active}
        "prompts": 0,
        "replies": 0,
        "tokens_in": 0,
        "tokens_out": 0,
        "thinking": 0,
        "stops": 0,
        "phrases": collections.Counter(),
        "swears": collections.Counter(),
        "words": collections.Counter(),
        "sent": collections.Counter(),
        "sent_swears": 0,
        "sent_ids": set(),
        "tool_seen": set(),
        "openers": collections.Counter(),
        "questions": 0,
        "exclaims": 0,
        "prompt_words": 0,
        "prompt_lengths": [],
        "longest_prompt": 0,
        "latest": None,      # latest-at-night prompt time (00:00-04:59 counts as "late")
        "earliest": None,    # earliest-in-the-morning prompt (05:00-11:59)
        "cache_read": 0,
        "cache_write": 0,
        "cost": 0.0,
        "models": collections.Counter(),       # replies per model
        "model_tokens": collections.Counter(),
        "tools": collections.Counter(),
        "skills": collections.Counter(),
        "mcp": collections.Counter(),
        "projects": collections.Counter(),
        "project_days": collections.defaultdict(set),   # project -> dates it was worked on
        "days": collections.Counter(),          # date -> prompts+replies
        "hours": collections.Counter(),         # prompts by hour
        "weekdays": collections.Counter(),
        "months": collections.Counter(),
        "subagent_replies": 0,
        "web": 0,
        "files_touched": set(),
        "first": None,
        "last": None,
        "sources": collections.Counter(),       # prompts per app (Claude Code, Codex)
        "source_sessions": collections.Counter(),
        "source_tokens": collections.Counter(),
    }
    seen_msg = set()
    seen_prompt = set()
    seen_tool = set()
    titles = {}
    roots = {}
    files = sorted(root.rglob("*.jsonl")) if root and root.exists() else []
    for i, f in enumerate(files):
        if sys.stderr.isatty():
            print(f"\r  reading {i + 1}/{len(files)} sessions…", end="", file=sys.stderr)
        try:
            fh = open(f, encoding="utf-8", errors="replace")
        except OSError:
            continue
        with fh:
            for line in fh:
                if '"type":"assistant"' not in line and '"type":"user"' not in line and '"custom-title"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                t = d.get("type")
                sid = d.get("sessionId") or f.stem
                if t == "custom-title":
                    title = d.get("customTitle") or d.get("title")
                    if title:
                        titles[sid] = title
                    continue
                ts = parse_ts(d.get("timestamp", ""))
                if not ts or (year and ts.year != year):
                    continue
                sess = S["sessions"].setdefault(sid, {"first": ts, "last": ts, "msgs": 0, "title": None, "times": []})
                sess["first"] = min(sess["first"], ts)
                sess["last"] = max(sess["last"], ts)
                sess["msgs"] += 1
                sess["times"].append(ts)
                S["first"] = ts if not S["first"] or ts < S["first"] else S["first"]
                S["last"] = ts if not S["last"] or ts > S["last"] else S["last"]
                msg = d.get("message") or {}
                cwd = d.get("cwd")
                root = roots.setdefault(sid, cwd)
                if t == "user":
                    c = msg.get("content")
                    if not d.get("isSidechain") and isinstance(c, list) and any(
                            isinstance(b, dict) and b.get("type") == "text" and b.get("text", "").startswith("[Request interrupted")
                            for b in c):
                        S["stops"] += 1
                    text = typed_text(d)
                    # One prompt can be stored as several records (text, pasted images...): count it once.
                    pid = d.get("promptId") or d.get("uuid")
                    if text is not None and pid not in seen_prompt:
                        seen_prompt.add(pid)
                        S["prompts"] += 1
                        S["sources"]["Claude Code"] += 1
                        sess["prompts"] = sess.get("prompts", 0) + 1
                        note_prompt(S, text, ts)
                    continue
                # assistant
                mid = msg.get("id") or d.get("requestId") or d.get("uuid")
                first_block = mid not in seen_msg
                seen_msg.add(mid)
                model = msg.get("model") or "unknown"
                if model.startswith("<"):
                    continue
                if first_block:
                    S["replies"] += 1
                    if d.get("isSidechain"):
                        S["subagent_replies"] += 1
                    else:
                        sess["replies"] = sess.get("replies", 0) + 1
                    S["models"][model] += 1
                    S["days"][ts.date().isoformat()] += 1
                    u = msg.get("usage") or {}
                    ti = u.get("input_tokens", 0) or 0
                    to = u.get("output_tokens", 0) or 0
                    S["thinking"] += ((u.get("output_tokens_details") or {}).get("thinking_tokens") or 0)
                    cr = u.get("cache_read_input_tokens", 0) or 0
                    cw = u.get("cache_creation_input_tokens", 0) or 0
                    cc = u.get("cache_creation") or {}
                    cw1h = cc.get("ephemeral_1h_input_tokens", 0) or 0
                    cw5m = cw - cw1h
                    S["tokens_in"] += ti
                    S["tokens_out"] += to
                    S["cache_read"] += cr
                    S["cache_write"] += cw
                    S["model_tokens"][model] += ti + to + cr + cw
                    S["source_tokens"]["Claude Code"] += ti + to + cr + cw
                    pi, po, pc = price_for(model)
                    S["cost"] += (ti * pi + to * po + cr * pc + cw5m * pi * 1.25 + cw1h * pi * 2) / 1e6
                    stu = u.get("server_tool_use") or {}
                    S["web"] += (stu.get("web_search_requests") or 0) + (stu.get("web_fetch_requests") or 0)
                for b in msg.get("content") or []:
                    if not isinstance(b, dict) or b.get("type") != "tool_use":
                        continue
                    name = b.get("name", "")
                    inp = b.get("input") or {}
                    tid = b.get("id")
                    if tid:
                        if tid in seen_tool:
                            continue   # the same tool call can sit in more than one log record
                        seen_tool.add(tid)
                    if name.startswith("mcp__ccd_") or name in INTERNAL_TOOLS:
                        continue  # the app's own plumbing, not work
                    sent = sent_message(name, inp)
                    if sent and b.get("id") not in S["sent_ids"]:
                        S["sent_ids"].add(b.get("id"))
                        S["sent"][sent[0]] += 1
                        if sent[1] and _PHRASE_RE["swear"].search(sent[1]):
                            S["sent_swears"] += 1
                    if name == "Bash" and isinstance(inp, dict):
                        cmd = str(inp.get("command", ""))
                        for label, rx in OUTSIDE_APPS:
                            if rx.search(cmd):
                                S["mcp"][label] += 1
                    if name.startswith("mcp__"):
                        server = name.split("__")[1] if name.count("__") >= 2 else name
                        if re.match(r"^[0-9a-f]{8}-", server):
                            server = "Claude.ai apps"
                        else:
                            server = NICE_MCP.get(server, server.replace("plugin_", "").replace("_", " ").replace("-", " ").strip().title())
                        S["mcp"][server] += 1
                        S["tools"]["MCP"] += 1
                    else:
                        S["tools"][name] += 1
                    if name == "Skill" and isinstance(inp, dict) and inp.get("skill"):
                        S["skills"][inp["skill"].split(":")[-1]] += 1
                    fp = isinstance(inp, dict) and (inp.get("file_path") or inp.get("notebook_path"))
                    if fp:
                        if name in TOOL_GROUPS["build"]:
                            S["files_touched"].add(fp)
                        proj = project_of(fp, root)
                        if proj:
                            S["projects"][proj] += 3 if name in TOOL_GROUPS["build"] else 1
                            S["project_days"][proj].add(ts.date().isoformat())
    if sys.stderr.isatty():
        print("", file=sys.stderr)
    for sid, t in titles.items():
        if sid in S["sessions"]:
            S["sessions"][sid]["title"] = t
    S["source_sessions"]["Claude Code"] = len(S["sessions"])
    return S


# ---------- Codex (OpenAI) ----------
# Codex keeps one JSONL "rollout" per session in ~/.codex/sessions/YYYY/MM/DD/. Each line is
# {"timestamp", "type", "payload"}. What we read:
#   session_meta            session id, cwd, thread_source ("user", or e.g. "guardian_review" for helper threads)
#   turn_context            the model for the turn
#   event_msg/item_completed  item.type == "UserMessage": a prompt the person typed (newer Codex)
#   event_msg/user_message  a prompt (older Codex)
#   event_msg/turn_aborted  the person stopped a turn
#   response_item/message   role "assistant": a reply
#   token_usage_record      per-response token usage (newer); event_msg/token_count (older, cumulative)
#   response_item/custom_tool_call, function_call, local_shell_call: tool calls; "exec" runs a script
#                           that calls tools.<name>(...), so the inner calls are what we count.
CODEX_TOOL_NAMES = {"exec_command": "Shell", "shell": "Shell", "shell_command": "Shell", "local_shell_call": "Shell",
                    "container.exec": "Shell", "apply_patch": "Apply patch", "web__run": "Web search",
                    "web_search": "Web search", "web_search_call": "Web search", "view_image": "View image"}
CODEX_SKIP = {"update_plan", "wait", "write_stdin", "exec"}
_CODEX_NESTED = re.compile(r"tools\.([A-Za-z0-9_]+)\s*\(")
_PATCH_FILE = re.compile(r"^\*\*\* (?:Update|Add) File: (.+)$", re.M)
_CODEX_SCRATCH = re.compile(r"/Codex/\d{4}-\d{2}-\d{2}/")


def _codex_tool(S, name, src, sid, call_id, cwd, day=None):
    """Count one Codex tool call (src is its raw input or arguments text)."""
    if name in CODEX_SKIP:
        return
    tk = f"{sid}:{call_id}:{name}"
    if tk in S["tool_seen"]:
        return
    S["tool_seen"].add(tk)
    sent = sent_message(name, {"message": src} if isinstance(src, str) else src)
    key = f"{sid}:{call_id}:{name}"
    if sent and key not in S["sent_ids"]:
        S["sent_ids"].add(key)
        S["sent"][sent[0]] += 1
        text = src if isinstance(src, str) else json.dumps(src)
        if _PHRASE_RE["swear"].search(text):
            S["sent_swears"] += 1
    if name.startswith("mcp__"):
        server = name.split("__")[1] if name.count("__") >= 2 else name
        server = NICE_MCP.get(server, server.replace("plugin_", "").replace("_", " ").replace("-", " ").strip().title())
        S["mcp"][server] += 1
        S["tools"]["MCP"] += 1
        return
    nice = CODEX_TOOL_NAMES.get(name, name)
    S["tools"][nice] += 1
    if nice == "Apply patch" and isinstance(src, str):
        for fp in _PATCH_FILE.findall(src):
            fp = fp.strip()
            if not os.path.isabs(fp) and cwd:
                fp = os.path.join(cwd, fp)
            S["files_touched"].add(fp)
            proj = project_of(fp, cwd)
            if proj:
                S["projects"][proj] += 3
                if day:
                    S["project_days"][proj].add(day)


def collect_codex(S, root, year):
    files = sorted(root.rglob("*.jsonl")) if root and root.exists() else []
    seen_reply, seen_prompt, seen_resp = set(), set(), set()
    codex_sessions = 0
    for f in files:
        try:
            fh = open(f, encoding="utf-8", errors="replace")
        except OSError:
            continue
        sid, cwd, model, helper = f"codex:{f.stem}", None, "gpt", False
        has_items, has_usage_records, last_total = False, False, None
        rows = []
        with fh:
            for line in fh:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                rows.append(d)
                p = d.get("payload") or {}
                if d.get("type") == "token_usage_record":
                    has_usage_records = True
                if d.get("type") == "event_msg" and p.get("type") == "item_completed" and (p.get("item") or {}).get("type") == "UserMessage":
                    has_items = True
        counted = False
        for d in rows:
            t, p = d.get("type"), d.get("payload") or {}
            if t == "session_meta":
                sid = "codex:" + str(p.get("id") or p.get("session_id") or f.stem)
                cwd = p.get("cwd") or cwd
                src = p.get("thread_source")
                helper = bool(src and src != "user") or isinstance(p.get("source"), dict)
                continue
            if t == "turn_context":
                model = p.get("model") or model
                cwd = p.get("cwd") or cwd
                continue
            ts = parse_ts(d.get("timestamp", ""))
            if not ts or (year and ts.year != year):
                continue
            ptype = p.get("type")
            # prompts
            text = None
            if not helper and t == "event_msg" and ptype == "item_completed":
                item = p.get("item") or {}
                if item.get("type") == "UserMessage" and item.get("id") not in seen_prompt:
                    seen_prompt.add(item.get("id"))
                    text = " ".join(c.get("text", "") for c in item.get("content") or [] if isinstance(c, dict)).strip()
            elif not helper and not has_items and t == "event_msg" and ptype == "user_message":
                text = (p.get("message") or "").strip()
                if text.startswith("<"):
                    text = None
            if text is not None:
                S["prompts"] += 1
                S["sources"]["Codex"] += 1
                note_prompt(S, clean_typed(text) or text, ts)
            if t == "event_msg" and ptype == "turn_aborted" and not helper:
                S["stops"] += 1
            # replies
            is_reply = t == "response_item" and ptype == "message" and p.get("role") == "assistant"
            if is_reply:
                rid = p.get("id") or f"{sid}:{d.get('timestamp')}"
                if rid in seen_reply:
                    continue
                seen_reply.add(rid)
                S["replies"] += 1
                if helper:
                    S["subagent_replies"] += 1
                S["models"][model] += 1
                S["days"][ts.date().isoformat()] += 1
            # tokens
            usage = None
            if t == "token_usage_record":
                rid = p.get("response_id") or f"{sid}:{d.get('timestamp')}"
                if rid not in seen_resp:
                    seen_resp.add(rid)
                    usage = p.get("usage") or {}
            elif t == "event_msg" and ptype == "token_count" and not has_usage_records:
                last_total = ((p.get("info") or {}).get("total_token_usage")) or last_total
            if usage:
                _codex_usage(S, usage, model)
            # tool calls
            if t == "response_item" and ptype in ("custom_tool_call", "function_call", "local_shell_call"):
                name = p.get("name") or ptype
                src = p.get("input") if ptype == "custom_tool_call" else p.get("arguments") or p.get("action") or ""
                call_id = p.get("call_id") or p.get("id")
                if name == "exec" and isinstance(src, str):
                    for k, inner in enumerate(_CODEX_NESTED.findall(src)):
                        _codex_tool(S, inner, src, sid, f"{call_id}.{k}", cwd, ts.date().isoformat())
                else:
                    if isinstance(src, str) and src.startswith("{"):
                        try:
                            src = json.loads(src)
                        except ValueError:
                            pass
                    _codex_tool(S, name, src if isinstance(src, (str, dict)) else str(src), sid, call_id, cwd, ts.date().isoformat())
            # session timeline (prompts, replies and tool calls)
            if not helper and (text is not None or is_reply or ptype in ("custom_tool_call", "function_call", "local_shell_call")):
                sess = S["sessions"].setdefault(sid, {"first": ts, "last": ts, "msgs": 0, "title": None, "times": []})
                sess["first"] = min(sess["first"], ts)
                sess["last"] = max(sess["last"], ts)
                sess["msgs"] += 1
                sess["times"].append(ts)
                S["first"] = ts if not S["first"] or ts < S["first"] else S["first"]
                S["last"] = ts if not S["last"] or ts > S["last"] else S["last"]
                if text is not None:
                    sess["prompts"] = sess.get("prompts", 0) + 1
                if is_reply:
                    sess["replies"] = sess.get("replies", 0) + 1
                cproj = project_of(cwd.rstrip("/") + "/", cwd) if cwd and not _CODEX_SCRATCH.search(cwd + "/") else None
                if cproj and text is not None:
                    S["project_days"][cproj].add(ts.date().isoformat())
                if not counted and not helper:
                    counted = True
                    codex_sessions += 1
                    if cproj:
                        S["projects"][cproj] += 1
        if last_total:   # older Codex: only cumulative totals per session
            _codex_usage(S, last_total, model)
    S["source_sessions"]["Codex"] = codex_sessions
    return S


def _codex_usage(S, u, model):
    inp = u.get("input_tokens", 0) or 0
    cached = u.get("cached_input_tokens", 0) or 0
    cw = u.get("cache_write_input_tokens", 0) or 0
    out = u.get("output_tokens", 0) or 0          # includes reasoning tokens
    fresh = max(inp - cached - cw, 0)
    S["tokens_in"] += fresh
    S["tokens_out"] += out
    S["thinking"] += u.get("reasoning_output_tokens", 0) or 0
    S["cache_read"] += cached
    S["cache_write"] += cw
    S["model_tokens"][model] += inp + out
    S["source_tokens"]["Codex"] += inp + out
    pi, po, pc = price_for(model)
    S["cost"] += (fresh * pi + cw * pi + cached * pc + out * po) / 1e6


def summarize(S, year, name, hide_projects):
    sessions = S["sessions"]
    if not sessions:
        return None
    # Active time per session: sum gaps under 30 minutes.
    total_active = 0.0
    longest = (0, None)
    for sid, s in sessions.items():
        times = sorted(s["times"])
        act = sum(min((b - a).total_seconds(), 600) for a, b in zip(times, times[1:]))
        total_active += act
        if act > longest[0]:
            longest = (act, s)
    # The chat with the most back-and-forth (your prompts + Claude's main replies).
    chattiest = max(sessions.values(), key=lambda s: s.get("prompts", 0) + s.get("replies", 0), default=None)
    if chattiest and chattiest.get("prompts", 0) + chattiest.get("replies", 0) == 0:
        chattiest = None
    # The project you kept coming back to: worked on across the most separate days,
    # plus the longest break before you returned to it.
    comeback = None
    if S["project_days"]:
        pname, pdays = max(S["project_days"].items(), key=lambda kv: (len(kv[1]), S["projects"][kv[0]]))
        if len(pdays) >= 2:
            ds = sorted(dt.date.fromisoformat(x) for x in pdays)
            gap, gfrom, gto = 0, None, None
            for a_, b_ in zip(ds, ds[1:]):
                if (b_ - a_).days > gap:
                    gap, gfrom, gto = (b_ - a_).days, a_, b_
            comeback = {"name": pname, "days": len(ds), "first": ds[0].isoformat(), "last": ds[-1].isoformat(),
                        "gap": gap, "gapFrom": gfrom.isoformat() if gfrom else None, "gapTo": gto.isoformat() if gto else None,
                        "isTop": bool(S["projects"]) and S["projects"].most_common(1)[0][0] == pname}
    days = sorted(S["days"])
    # Longest streak of consecutive active days.
    best = cur = 0
    prev = None
    for d in days:
        dd = dt.date.fromisoformat(d)
        cur = cur + 1 if prev and (dd - prev).days == 1 else 1
        best = max(best, cur)
        prev = dd
    busiest_day, busiest_n = S["days"].most_common(1)[0] if S["days"] else (None, 0)
    peak_hour = S["hours"].most_common(1)[0][0] if S["hours"] else 12
    peak_wd = S["weekdays"].most_common(1)[0][0] if S["weekdays"] else 0
    wd_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

    groups = {g: sum(S["tools"][t] for t in ts) for g, ts in TOOL_GROUPS.items()}
    groups["connect"] = S["tools"]["MCP"]
    total_tools = sum(S["tools"].values()) or 1
    lead = max(groups, key=groups.get)
    night = sum(S["hours"][h] for h in (22, 23, 0, 1, 2, 3, 4))
    early = sum(S["hours"][h] for h in (5, 6, 7, 8))
    allp = sum(S["hours"].values()) or 1
    if night / allp > 0.22:
        when = "Night Owl"
    elif early / allp > 0.18:
        when = "Early Bird"
    elif S["weekdays"][5] + S["weekdays"][6] > allp * 0.3:
        when = "Weekend Warrior"
    else:
        when = "Daylight"
    archetypes = {
        "build": ("Builder", "You don't talk about it, you ship it. Most of your sessions end with files written."),
        "explore": ("Explorer", "You read before you write. Claude spent its time digging through code, docs and the web for you."),
        "run": ("Operator", "Commands, scripts, builds, installs. You treat Claude like a co-pilot with the keys to the terminal."),
        "delegate": ("Conductor", "Why do one thing at a time? You run whole teams of agents."),
        "connect": ("Connector", "Your Claude reaches into other apps: browsers, editors, design tools, all wired together."),
    }
    arch_name, arch_line = archetypes[lead]
    archetype = f"The {when} {arch_name}" if when != "Daylight" else f"The {arch_name}"

    tokens_total = S["tokens_in"] + S["tokens_out"] + S["cache_read"] + S["cache_write"]
    words_out = int(max(S["tokens_out"] - S["thinking"], 0) * 0.75)
    def clock(entry):
        if not entry:
            return None
        t = entry[1]
        return {"time": t.strftime("%I:%M %p").lstrip("0"), "date": t.date().isoformat()}
    top_models = [{"name": pretty_model(m), "replies": n} for m, n in S["models"].most_common(6)]
    # merge same pretty names
    merged = collections.OrderedDict()
    for m in top_models:
        merged[m["name"]] = merged.get(m["name"], 0) + m["replies"]
    top_models = [{"name": k, "replies": v} for k, v in sorted(merged.items(), key=lambda x: -x[1])][:5]

    tools_clean = collections.Counter({k: v for k, v in S["tools"].items() if k not in ("MCP",)})
    data = {
        "name": name,
        "year": year,
        "range": [S["first"].date().isoformat(), S["last"].date().isoformat()],
        "sessions": len(sessions),
        "activeDays": len(days),
        "streak": best,
        "prompts": S["prompts"],
        "replies": S["replies"],
        "subagentReplies": S["subagent_replies"],
        "hours": round(total_active / 3600, 1),
        "longestSession": {
            "hours": round(longest[0] / 3600, 1),
            "title": None if hide_projects else (longest[1] or {}).get("title"),
            "date": (longest[1] or {}).get("first").date().isoformat() if longest[1] else None,
        },
        "busiestDay": {"date": busiest_day, "messages": busiest_n},
        "chattiest": None if not chattiest else {
            "prompts": chattiest.get("prompts", 0), "replies": chattiest.get("replies", 0),
            "title": None if hide_projects else chattiest.get("title"),
            "date": chattiest["first"].date().isoformat(),
            "hours": round(sum(min((b - a).total_seconds(), 600) for a, b in zip(sorted(chattiest["times"]), sorted(chattiest["times"])[1:])) / 3600, 1),
        },
        "comeback": None if hide_projects else comeback,
        "peakHour": peak_hour,
        "peakWeekday": wd_names[peak_wd],
        "hourly": [S["hours"][h] for h in range(24)],
        "monthly": [S["months"][m] for m in range(1, 13)],
        "calendar": dict(S["days"]),
        "tokens": {
            "total": tokens_total,
            "input": S["tokens_in"],
            "output": S["tokens_out"],
            "cacheRead": S["cache_read"],
            "cacheWrite": S["cache_write"],
        },
        "wordsWritten": words_out,
        "novels": round(words_out / 90000, 1),
        "thinkingWords": int(S["thinking"] * 0.75),
        "promptWords": S["prompt_words"],
        "avgPromptWords": round(S["prompt_words"] / max(S["prompts"], 1)),
        "typicalPromptWords": int(sorted(S["prompt_lengths"])[len(S["prompt_lengths"]) // 2]) if S["prompt_lengths"] else 0,
        "longestPrompt": S["longest_prompt"],
        "phrases": dict(S["phrases"]),
        "swears": [{"name": k, "count": v} for k, v in S["swears"].most_common() if v],
        "sources": {k: {"prompts": S["sources"][k], "sessions": S["source_sessions"][k], "tokens": S["source_tokens"][k]}
                    for k in ("Claude Code", "Codex") if S["source_sessions"][k] or S["sources"][k]},
        "sent": {"total": sum(S["sent"].values()), "swears": S["sent_swears"],
                 "apps": [{"name": k, "count": v} for k, v in S["sent"].most_common(5)]},
        "openers": [{"name": k, "count": v} for k, v in S["openers"].most_common(3)],
        "questions": S["questions"],
        "exclaims": S["exclaims"],
        "stops": S["stops"],
        "latest": clock(S["latest"]),
        "earliest": clock(S["earliest"]),
        "apiValue": round(S["cost"]),
        "models": top_models,
        "tools": [{"name": k, "count": v} for k, v in tools_clean.most_common(6)],
        "toolCalls": sum(S["tools"].values()),
        "skills": [{"name": k, "count": v} for k, v in S["skills"].most_common(5)],
        "mcp": [{"name": k, "count": v} for k, v in S["mcp"].most_common(6)],
        "projects": [] if hide_projects else [{"name": k, "score": v} for k, v in S["projects"].most_common(5)],
        "projectCount": len(S["projects"]),
        "filesEdited": len(S["files_touched"]),
        "webLookups": S["web"],
        "toolMix": {k: round(v * 100 / total_tools) for k, v in groups.items()},
        "archetype": archetype,
        "topWords": [] if hide_projects else [
            {"name": (w[0] + "*" * (len(w) - 2) + w[-1]) if len(w) > 2 and _PHRASE_RE["swear"].search(w) else w, "count": c}
            for w, c in S["words"].most_common(8)],
        "personalities": {"moods": ["Night Owl", "Early Bird", "Weekend Warrior", "Daylight"],
                          "types": [v[0] for v in archetypes.values()]},
        "archetypeLine": arch_line,
        "generated": dt.datetime.now().strftime("%-d %b %Y") if os.name != "nt" else dt.datetime.now().strftime("%d %b %Y"),
    }
    return data


def _short_tokens(n):
    return f"{n / 1e9:.2f}B" if n >= 1e9 else f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n:,}"


def main():
    ap = argparse.ArgumentParser(description="Make your Claude Code Wrapped.")
    ap.add_argument("--year", type=int, default=dt.date.today().year)
    ap.add_argument("--all", action="store_true", help="every session, not just one year")
    ap.add_argument("--name", default="", help="name shown on the cards")
    ap.add_argument("--out", default="", help="output HTML path")
    ap.add_argument("--root", default=str(Path.home() / ".claude" / "projects"), help="Claude Code history folder")
    ap.add_argument("--codex-root", default=str(Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "sessions"),
                    help="Codex history folder")
    ap.add_argument("--no-codex", action="store_true", help="leave Codex history out")
    ap.add_argument("--no-claude", action="store_true", help="leave Claude Code history out")
    ap.add_argument("--json", action="store_true", help="also print the stats as JSON")
    ap.add_argument("--hide-projects", action="store_true", help="leave project names, session titles and your most-used words out")
    ap.add_argument("--alias", action="append", default=[], metavar="OLD=NEW",
                    help="merge a renamed project into its new name (repeatable)")
    ap.add_argument("--no-sound", action="store_true", help="leave the music and sound effects out (smaller file)")
    ap.add_argument("--no-open", action="store_true", help="don't open the page when done")
    a = ap.parse_args()

    root = None if a.no_claude else Path(os.path.expanduser(a.root))
    croot = None if a.no_codex else Path(os.path.expanduser(a.codex_root))
    if not (root and root.exists()) and not (croot and croot.exists()):
        sys.exit(f"No Claude Code history at {a.root} and no Codex history at {a.codex_root}.")
    year = None if a.all else a.year
    S = collect(root, year)
    collect_codex(S, croot, year)
    for pair in a.alias:
        if "=" in pair:
            old, new = (x.strip() for x in pair.split("=", 1))
            S["projects"][new] += S["projects"].pop(old, 0)
            S["project_days"][new] |= S["project_days"].pop(old, set())
    data = summarize(S, year or "All time", a.name, a.hide_projects)
    if not data:
        sys.exit(f"No sessions found for {year or 'any year'} in the Claude Code or Codex history.")
    if a.json:
        print(json.dumps(data, indent=2))
    html = TEMPLATE.read_text(encoding="utf-8")
    blob = json.dumps(data).replace("</", "<\\/")
    html = html.replace("/*__WRAPPED_DATA__*/null", blob)
    # Inline the sounds (made with earshot, free to use) so the page stays a single file.
    snd_dir = HERE.parent / "assets" / "sounds"
    sounds = {}
    if not a.no_sound and snd_dir.is_dir():
        for f in sorted(snd_dir.glob("*.webm")):
            sounds[f.stem] = "data:audio/webm;base64," + base64.b64encode(f.read_bytes()).decode()
    html = html.replace("/*__WRAPPED_SOUNDS__*/null", json.dumps(sounds) if sounds else "null")
    # Inline the two fonts (Unbounded and Rubik, both SIL Open Font License), subset to Latin.
    font_dir = HERE.parent / "assets" / "fonts"
    faces = []
    for fam, fname in (("Unbounded", "Unbounded.woff2"), ("Rubik", "Rubik.woff2")):
        f = font_dir / fname
        if f.is_file():
            faces.append(f'@font-face{{font-family:"{fam}";font-weight:200 900;font-display:block;'
                         f'src:url(data:font/woff2;base64,{base64.b64encode(f.read_bytes()).decode()}) format("woff2")}}')
    html = html.replace("/*__WRAPPED_FONTS__*/", "\n".join(faces))
    out = Path(os.path.expanduser(a.out)) if a.out else Path.cwd() / f"claude-wrapped-{year or 'all'}.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"Wrote {out}")
    print(f"  {data['sessions']} sessions · {data['activeDays']} active days · {data['prompts']} prompts · "
          f"{_short_tokens(data['tokens']['total'])} tokens · ≈${data['apiValue']:,} at API prices · {data['archetype']}")
    if not a.no_open:
        try:
            webbrowser.open(out.as_uri())
        except Exception:
            pass


if __name__ == "__main__":
    main()
