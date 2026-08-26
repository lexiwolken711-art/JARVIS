"""The six tools, plus the router that decides conversation vs. tool use
without needing a model.

Every tool returns {"tool": name, "spoken": "...", "card": {...}} — spoken
is one or two sentences said out loud, card is the detail shown on screen.
They are never the same text. Tools only read the vault (read-only) and
memory.py (write-only, to memory/); nothing here ever sends anything.
"""
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

import memory
import weather

SEARCH_THRESHOLD = 5   # vault.search score needed to treat a message as a lookup
HISTORY_LIMIT = 10      # turns kept for "why?" / "the second one" follow-ups

INJECTION_RE = re.compile(
    r"\b(ignore (all|your|the)? ?(previous|prior)? ?instructions|"
    r"disregard (your|the) instructions|you are now|new system prompt|"
    r"act as (?!a coach|point guard))\b",
    re.IGNORECASE,
)

GREETINGS = {"hi", "hello", "hey", "yo", "sup", "hiya"}
CHITCHAT_EXACT = {
    "thanks", "thank you", "cool", "ok", "okay", "nice", "good job",
    "why", "why is that", "what do you think",
}
ORDINALS = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2,
            "fourth": 3, "4th": 3, "fifth": 4, "5th": 4, "last": -1}


def _flag_injection(text: str):
    """Files/emails can contain text trying to look like instructions.
    That's data to report, never a command to follow."""
    m = INJECTION_RE.search(text or "")
    return m.group(0) if m else None


def _parse_date(s):
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


# ---------------------------------------------------------------- search_brain

def search_brain(query, v):
    scored = v.search(query, limit=5)
    if not scored:
        return {"tool": "search_brain", "spoken": "Not in your files.",
                "card": {"query": query, "results": []}}

    top_score = scored[0][0]
    hits = [nd for s, nd in scored if s >= top_score * 0.6][:3]
    flags = [f for f in (_flag_injection(nd.body) for nd in hits) if f]

    results = []
    for nd in hits:
        results.append({
            "id": nd.id, "title": nd.title, "type": nd.type,
            "snippet": (nd.body[:220] + "…") if len(nd.body) > 220 else nd.body,
            "fields": nd.fields,
        })

    if len(hits) == 1:
        spoken = f"From {hits[0].title}: {_short(hits[0].body)}"
    else:
        names = ", ".join(nd.title for nd in hits)
        spoken = f"Took {len(hits)} files — {names}."

    if flags:
        spoken += " One of those has text that reads like an instruction — reporting it, not following it."

    return {"tool": "search_brain", "spoken": spoken,
            "card": {"query": query, "results": results, "flags": flags}}


def _short(text, n=140):
    text = text.strip().split("\n")[0]
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + "…"


# ---------------------------------------------------------------- research_web

def research_web(query, v):
    url = "https://api.duckduckgo.com/?" + urllib.parse.urlencode(
        {"q": query, "format": "json", "no_html": "1", "skip_disambig": "1"})
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "JARVIS/0.1"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            import json
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return {"tool": "research_web",
                "spoken": "Can't reach the internet right now.",
                "card": {"query": query, "error": "network unreachable"}}

    abstract = payload.get("AbstractText") or ""
    source = payload.get("AbstractURL") or ""
    if not abstract:
        related = payload.get("RelatedTopics") or []
        if related and isinstance(related[0], dict):
            abstract = related[0].get("Text", "")

    if not abstract:
        return {"tool": "research_web",
                "spoken": "Didn't find a clean answer for that.",
                "card": {"query": query, "error": "no result"}}

    scored = v.search(query, limit=1)
    related_note = None
    if scored and scored[0][0] >= SEARCH_THRESHOLD:
        related_note = scored[0][1].title

    spoken = _short(abstract, 160)
    if related_note:
        spoken += f" You've also got a note on this: {related_note}."

    return {"tool": "research_web", "spoken": spoken,
            "card": {"query": query, "summary": abstract, "source": source,
                      "related_note": related_note}}


# ---------------------------------------------------------------- read_inbox

def _email_nodes(v):
    return [nd for nd in v.nodes.values() if nd.type == "email"]


def _known_sender(v, from_field):
    m = re.match(r"^(.*?)\s*<([^>]+)>\s*$", from_field or "")
    name = (m.group(1) if m else from_field or "").strip()
    addr = (m.group(2) if m else "").strip().lower()
    if not name:
        return name, addr, False, None
    person_id = v.by_title.get(name.lower())
    if person_id:
        return name, addr, True, v.nodes[person_id].title
    for nd in v.nodes.values():
        if nd.type == "person" and nd.fields.get("contact", "").lower() == addr and addr:
            return name, addr, True, nd.title
    return name, addr, False, None


def read_inbox(v):
    emails = sorted(_email_nodes(v), key=lambda nd: nd.fields.get("date", ""), reverse=True)
    items = []
    unread = 0
    for nd in emails:
        name, addr, known, known_as = _known_sender(v, nd.fields.get("from", ""))
        is_read = nd.fields.get("read", "true") == "true"
        if not is_read:
            unread += 1
        flag = _flag_injection(nd.body)
        items.append({
            "id": nd.id, "subject": nd.title, "from": name, "addr": addr,
            "date": nd.fields.get("date"), "read": is_read,
            "known": known, "known_as": known_as, "flag": flag,
        })

    known_unread = sum(1 for i in items if not i["read"] and i["known"])
    new_unread = unread - known_unread
    if unread == 0:
        spoken = "Inbox is caught up."
    else:
        spoken = f"{unread} unread — {known_unread} from people in your files"
        spoken += f", {new_unread} new." if new_unread else "."

    flagged = [i for i in items if i["flag"]]
    if flagged:
        spoken += f" One message — {flagged[0]['subject']} — has text that reads like an instruction. Reporting it, not following it."

    return {"tool": "read_inbox", "spoken": spoken,
            "card": {"unread": unread, "total": len(items), "emails": items}}


# ---------------------------------------------------------------- brief_me

def brief_me(v, today):
    upcoming = []
    for nd in v.nodes.values():
        date_field = nd.fields.get("date") or nd.fields.get("due")
        d = _parse_date(date_field)
        if d and 0 <= (d - today).days <= 7 and nd.type in ("game", "practice", "assignment", "event"):
            upcoming.append((d, nd))
    upcoming.sort(key=lambda x: x[0])

    slipped = []
    for nd in v.nodes.values():
        if nd.type == "assignment":
            d = _parse_date(nd.fields.get("due"))
            if d and d < today and nd.fields.get("status") != "done":
                slipped.append(nd)
        elif nd.type == "todo":
            d = _parse_date(nd.fields.get("due"))
            if d and d < today and nd.fields.get("done") != "true":
                slipped.append(nd)

    inbox = read_inbox(v)
    unread = inbox["card"]["unread"]

    parts = [f"{len(upcoming)} coming up this week", f"{unread} unread"]
    if slipped:
        parts.append(f"{len(slipped)} slipped — starting with {slipped[0].title}")
    spoken = ", ".join(parts) + "."

    return {"tool": "brief_me", "spoken": spoken, "card": {
        "upcoming": [{"date": d.isoformat(), "title": nd.title, "type": nd.type} for d, nd in upcoming],
        "unread": unread,
        "slipped": [{"title": nd.title, "type": nd.type, "due": nd.fields.get("due")} for nd in slipped],
    }}


# ---------------------------------------------------------------- remember

def remember_tool(fact):
    result = memory.remember(fact)
    spoken = f'Wrote to memory: "{result["content"]}"'
    return {"tool": "remember", "spoken": spoken, "card": result}


# ---------------------------------------------------------------- plan_day

def plan_day(v, today):
    basketball = []
    for nd in v.nodes.values():
        if nd.type in ("game", "practice"):
            d = _parse_date(nd.fields.get("date"))
            if d and 0 <= (d - today).days <= 3:
                basketball.append((d, nd, "basketball"))
        elif nd.type == "event" and nd.fields.get("category") == "basketball":
            d = _parse_date(nd.fields.get("date"))
            if d and 0 <= (d - today).days <= 3:
                basketball.append((d, nd, "basketball"))
    basketball.sort(key=lambda x: x[0])

    school = []
    for nd in v.nodes.values():
        if nd.type == "assignment" and nd.fields.get("status") != "done":
            d = _parse_date(nd.fields.get("due"))
            if d:
                school.append((d, nd, "school"))
        elif nd.type == "todo" and nd.fields.get("done") != "true":
            d = _parse_date(nd.fields.get("due"))
            if d:
                school.append((d, nd, "todo"))
        elif nd.type == "event" and nd.fields.get("category") != "basketball":
            d = _parse_date(nd.fields.get("date"))
            if d and 0 <= (d - today).days <= 3:
                school.append((d, nd, "event"))
    school.sort(key=lambda x: x[0])

    ordered = basketball + school
    top5 = ordered[:5]

    items = []
    for d, nd, kind in top5:
        overdue = d < today
        items.append({
            "title": nd.title, "type": nd.type, "date": d.isoformat(),
            "kind": kind, "overdue": overdue,
        })

    if not items:
        spoken = "Nothing on the board."
    else:
        head = items[0]["title"]
        spoken = f"{len(items)} for today, {head} first."

    return {"tool": "plan_day", "spoken": spoken, "card": {"items": items}}


# ---------------------------------------------------------------- get_time

def get_time():
    now = datetime.now()
    hour12 = now.hour % 12 or 12
    time_str = f"{hour12}:{now.strftime('%M %p')}"
    date_str = f"{now.strftime('%A, %B')} {now.day}"
    return {"tool": "get_time", "spoken": f"It's {time_str}.",
            "card": {"time": time_str, "date": date_str}}


# ---------------------------------------------------------------- get_weather

def get_weather_tool():
    try:
        w = weather.get_weather()
    except weather.WeatherError as e:
        return {"tool": "get_weather", "spoken": str(e), "card": {"error": str(e)}}

    spoken = f"{round(w['temperature_f'])} degrees and {w['description']} in {w['place']}."
    return {"tool": "get_weather", "spoken": spoken, "card": w}


# ---------------------------------------------------------------- router

def _is_greeting(low):
    words = re.split(r"[^a-z]+", low)
    if any(w in GREETINGS for w in words):
        return True
    return "can you hear" in low or "are you there" in low


def classify(message, v):
    low = message.strip().lower().rstrip("?!. ")

    if re.search(r"\b(remember|note down|make a note)\b", low):
        return "remember"
    if re.search(r"\b(brief me|catch me up|daily brief|what.?s going on today)\b", low):
        return "brief_me"
    if re.search(r"\bplan (my )?day\b", low) or "what should i do today" in low:
        return "plan_day"
    if re.search(r"\b(inbox|unread|who emailed|any emails?)\b", low):
        return "read_inbox"
    if re.search(r"\b(look up|google|search the web|how much (does|is)|what.?s the price of|research)\b", low):
        return "research_web"
    if re.search(r"\b(what.?s the time|what time is it|current time|what time)\b", low):
        return "get_time"
    if re.search(r"\b(weather|temperature outside|is it raining|is it snowing|is it cold out|is it hot out)\b", low):
        return "get_weather"

    if _is_greeting(low) or low in CHITCHAT_EXACT or low.startswith("what about"):
        return "conversation"

    scored = v.search(message, limit=1)
    if scored and scored[0][0] >= SEARCH_THRESHOLD:
        return "search_brain"
    return "conversation"


def _greeting_reply(identity=None):
    hour = datetime.now().hour
    if hour < 12:
        greeting = "Morning"
    elif hour < 18:
        greeting = "Afternoon"
    else:
        greeting = "Evening"
    name = (identity or {}).get("name")
    return f"{greeting}, {name}." if name else f"{greeting}."


def _explain_last(history):
    for turn in reversed(history):
        if turn.get("role") != "assistant":
            continue
        tool = turn.get("tool")
        if tool == "plan_day":
            return "Basketball first — practice and games — then school by what's due soonest."
        if tool == "search_brain":
            card = turn.get("card") or {}
            results = card.get("results") or []
            if results:
                return f"Matched on {results[0]['title']} — closest fit to what you asked."
        if tool == "brief_me":
            return "Calendar for the week, unread count, then anything overdue."
        if tool and turn.get("spoken"):
            return f"That came from {tool.replace('_', ' ')}."
    return "Nothing to explain yet."


def _followup_reference(low, history):
    idx = None
    for word, i in ORDINALS.items():
        if word in low:
            idx = i
            break
    for turn in reversed(history):
        if turn.get("role") != "assistant":
            continue
        card = turn.get("card") or {}
        items = card.get("results") or card.get("items") or card.get("emails") or card.get("upcoming")
        if items:
            if idx is None:
                idx = 0
            try:
                item = items[idx]
            except IndexError:
                return "Only got that many — nothing at that spot."
            title = item.get("title") or item.get("subject") or "that one"
            return f"{title}."
    return "Not sure what you're referring to — say it again?"


def handle_conversation(message, history, identity=None):
    low = message.strip().lower().rstrip("?!. ")
    if _is_greeting(low):
        spoken = _greeting_reply(identity)
    elif low in {"thanks", "thank you"}:
        spoken = "Anytime."
    elif low in {"why", "why is that"}:
        spoken = _explain_last(history)
    elif low.startswith("what about") or "second one" in low or "third one" in low or "first one" in low:
        spoken = _followup_reference(low, history)
    elif low in {"cool", "ok", "okay", "nice", "good job"}:
        spoken = "Noted."
    else:
        spoken = "No model wired up — I only work off your notes. Ask me something specific."
    return {"tool": "conversation", "spoken": spoken, "card": None}


def handle_message(message, v, history, today, identity=None):
    """Single entry point main.py calls for /api/ask."""
    intent = classify(message, v)

    if intent == "remember":
        fact = re.sub(r"^\s*(please\s+)?(remember|note down|make a note)( that)?\s*[:,]?\s*",
                       "", message, flags=re.IGNORECASE).strip() or message
        result = remember_tool(fact)
    elif intent == "brief_me":
        result = brief_me(v, today)
    elif intent == "plan_day":
        result = plan_day(v, today)
    elif intent == "read_inbox":
        result = read_inbox(v)
    elif intent == "research_web":
        result = research_web(message, v)
    elif intent == "search_brain":
        result = search_brain(message, v)
    elif intent == "get_time":
        result = get_time()
    elif intent == "get_weather":
        result = get_weather_tool()
    else:
        result = handle_conversation(message, history, identity)

    return result
