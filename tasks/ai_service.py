from datetime import date, timedelta
import json
import os
import re
from typing import Any
from django.utils import timezone

try:
    from google import genai
    from google.genai import types
except ImportError:
    genai = None
    types = None


def _get_client():
    """Return a google.genai Client if SDK and API key are available, else None."""
    if genai is None:
        return None
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        return None
    return genai.Client(api_key=api_key)


def _extract_json_object(text: str) -> dict[str, Any]:
    """Safely parse a JSON object from model output, even if wrapped in fences."""
    if not text:
        return {}
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.IGNORECASE | re.MULTILINE)
    try:
        data = json.loads(cleaned)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if match:
            try:
                data = json.loads(match.group(0))
                return data if isinstance(data, dict) else {}
            except json.JSONDecodeError:
                return {}
        return {}


def _clamp_score(value: Any, default: int = 5) -> int:
    try:
        num = int(round(float(value)))
        return max(1, min(10, num))
    except (TypeError, ValueError):
        return default


def _parse_due_date(value: Any, today: date) -> date | None:
    if not value:
        return None
    if isinstance(value, date):
        return value
    text = str(value).strip().lower()
    if text in ("today",):
        return today
    if text in ("tomorrow", "tmrw"):
        return today + timedelta(days=1)
    match = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", text)
    if match:
        try:
            return date.fromisoformat(text)
        except ValueError:
            return None
    return None


def _heuristic_parse_task(prompt: str, today: date) -> dict[str, Any]:
    """Fallback natural-language parser when AI API is unavailable."""
    raw = prompt.strip()
    lower = raw.lower()

    due_date = None
    if "today" in lower:
        due_date = today
    elif "tomorrow" in lower:
        due_date = today + timedelta(days=1)
    else:
        in_days = re.search(r"\bin\s+(\d+)\s+days?\b", lower)
        if in_days:
            due_date = today + timedelta(days=int(in_days.group(1)))

    estimated_minutes = None
    hrs = re.search(r"\b(\d+(?:\.\d+)?)\s*(?:h|hr|hrs|hour|hours)\b", lower)
    mins = re.search(r"\b(\d+)\s*(?:m|min|mins|minute|minutes)\b", lower)
    if hrs:
        estimated_minutes = int(round(float(hrs.group(1)) * 60))
    elif mins:
        estimated_minutes = int(mins.group(1))

    hashtags = re.findall(r"#([a-zA-Z0-9_-]+)", raw)
    tags = [t.lower() for t in hashtags]
    for kw in ("urgent", "asap", "bug", "feature", "design", "study", "meeting", "work", "personal"):
        if re.search(rf"\b{kw}\b", lower) and kw not in tags:
            tags.append(kw)

    title = re.sub(r"#[a-zA-Z0-9_-]+", "", raw)
    title = re.sub(r"\b(due\s+(?:today|tomorrow)|by\s+(?:today|tomorrow))\b", "", title, flags=re.IGNORECASE)
    title = re.sub(r"\s{2,}", " ", title).strip(" .,-")
    if not title:
        title = raw[:120]

    return {
        "title": title[:255],
        "description": raw if len(raw) > len(title) else "",
        "due_date": due_date,
        "estimated_minutes": estimated_minutes,
        "tags": tags[:5],
    }


def parse_smart_task(natural_text: str) -> dict[str, Any]:
    """Parse natural-language input into structured task fields."""
    today = timezone.localdate()
    fallback = _heuristic_parse_task(natural_text, today)
    client = _get_client()
    if client is None:
        return fallback

    prompt = (
        f"Today's date is {today.isoformat()}.\n"
        "Extract structured task details from the user's natural-language input.\n"
        "Return ONLY valid JSON with keys:\n"
        '- "title": concise actionable task title (string)\n'
        '- "description": helpful context/notes (string)\n'
        '- "due_date": "YYYY-MM-DD" or null\n'
        '- "estimated_minutes": integer minutes or null\n'
        '- "tags": list of up to 5 short lowercase tag strings\n\n'
        f"User input: {natural_text}"
    )

    try:
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.2,
            ),
        )
        data = _extract_json_object(response.text or "")
        if not data:
            return fallback

        title = str(data.get("title") or fallback["title"]).strip()[:255] or fallback["title"]
        description = str(data.get("description") if data.get("description") is not None else fallback["description"]).strip()
        due_date = _parse_due_date(data.get("due_date"), today)
        if due_date is None and data.get("due_date") is None:
            due_date = fallback["due_date"]

        est = data.get("estimated_minutes")
        if est is not None:
            try:
                est = max(5, int(round(float(est))))
            except (TypeError, ValueError):
                est = fallback["estimated_minutes"]
        else:
            est = fallback["estimated_minutes"]

        raw_tags = data.get("tags")
        if isinstance(raw_tags, list):
            tags = [str(t).strip().lower().lstrip("#") for t in raw_tags if str(t).strip()][:5]
        else:
            tags = fallback["tags"]

        return {
            "title": title,
            "description": description,
            "due_date": due_date,
            "estimated_minutes": est,
            "tags": tags,
        }
    except Exception:
        return fallback


def score_task_priority(title: str, description: str = "", due_date: date | None = None) -> dict[str, Any]:
    """Score urgency (1-10) and importance (1-10) and return priority level."""
    from .models import Task

    today = timezone.localdate()
    combined = f"{title} {description}".lower()

    urgency = 5
    importance = 5
    if any(w in combined for w in ("urgent", "asap", "critical", "emergency", "blocker", "immediately")):
        urgency = 9
        importance = 9
    elif any(w in combined for w in ("important", "priority", "deadline", "launch", "exam", "interview")):
        importance = 8
        urgency = 7

    if due_date:
        days_left = (due_date - today).days
        if days_left <= 0:
            urgency = max(urgency, 9)
        elif days_left <= 2:
            urgency = max(urgency, 8)
        elif days_left <= 7:
            urgency = max(urgency, 6)

    client = _get_client()
    if client is not None:
        prompt = (
            f"Today's date is {today.isoformat()}.\n"
            "Score this task on urgency (1-10) and importance (1-10).\n"
            "Return ONLY valid JSON: {\"urgency_score\": int, \"importance_score\": int}\n\n"
            f"Title: {title}\n"
            f"Description: {description or 'None'}\n"
            f"Due date: {due_date.isoformat() if due_date else 'None'}"
        )
        try:
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.2,
                ),
            )
            data = _extract_json_object(response.text or "")
            if data:
                urgency = _clamp_score(data.get("urgency_score"), urgency)
                importance = _clamp_score(data.get("importance_score"), importance)
        except Exception:
            pass

    priority = Task.derive_priority(urgency, importance)
    return {
        "urgency_score": urgency,
        "importance_score": importance,
        "priority": priority,
    }


def decompose_task(title: str, description: str = "") -> list[str]:
    """Generate 3-5 concrete actionable subtasks for a task."""
    fallback = [
        f"Clarify requirements and scope for '{title}'",
        f"Gather resources needed for '{title}'",
        f"Execute core work on '{title}'",
        f"Review, test, and finalize '{title}'",
    ]

    client = _get_client()
    if client is None:
        return fallback

    prompt = (
        "Break this task into 3 to 5 concrete, actionable subtasks.\n"
        "Return ONLY valid JSON: {\"subtasks\": [\"step 1\", \"step 2\", ...]}\n\n"
        f"Title: {title}\n"
        f"Description: {description or 'None'}"
    )
    try:
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.4,
            ),
        )
        data = _extract_json_object(response.text or "")
        steps = data.get("subtasks")
        if isinstance(steps, list):
            cleaned = [str(s).strip() for s in steps if str(s).strip()][:5]
            if len(cleaned) >= 3:
                return cleaned
            if cleaned:
                return (cleaned + fallback)[:4]
    except Exception:
        pass

    return fallback


def semantic_search_tasks(query: str, tasks_queryset) -> list:
    """Rank tasks by semantic intent + keyword match and return matching Task instances."""
    tasks = list(tasks_queryset)
    q = (query or "").strip()
    if not q:
        return tasks

    q_lower = q.lower()
    keywords = [w for w in re.findall(r"[a-z0-9]+", q_lower) if len(w) > 1]

    def keyword_score(task) -> int:
        haystack = f"{task.title} {task.description} {task.tags} {task.priority}".lower()
        score = 0
        if q_lower in haystack:
            score += 10
        for kw in keywords:
            if kw in haystack:
                score += 3
        return score

    client = _get_client()
    if client is not None and tasks:
        task_payload = [
            {
                "id": t.id,
                "title": t.title,
                "description": (t.description or "")[:200],
                "tags": t.tags,
            }
            for t in tasks[:60]
        ]
        prompt = (
            "Given a user search query and a list of tasks, return matching task IDs ordered from most relevant to least relevant.\n"
            "Include tasks that match by meaning/intent even if exact words differ. Exclude clearly unrelated tasks.\n"
            'Return ONLY valid JSON: {"matched_ids": [1, 2, ...]}\n\n'
            f"Query: {q}\n"
            f"Tasks: {json.dumps(task_payload)}"
        )
        try:
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.2,
                ),
            )
            data = _extract_json_object(response.text or "")
            matched_ids = data.get("matched_ids")
            if isinstance(matched_ids, list):
                task_by_id = {t.id: t for t in tasks}
                ordered = []
                seen = set()
                for tid in matched_ids:
                    try:
                        tid_int = int(tid)
                    except (TypeError, ValueError):
                        continue
                    if tid_int in task_by_id and tid_int not in seen:
                        ordered.append(task_by_id[tid_int])
                        seen.add(tid_int)
                # Also append any strong exact-keyword matches the model may have skipped
                for t in tasks:
                    if t.id not in seen and keyword_score(t) >= 6:
                        ordered.append(t)
                        seen.add(t.id)
                return ordered
        except Exception:
            pass

    # Fallback: keyword + synonym expansion
    synonyms = {
        "workout": {"gym", "exercise", "run", "fitness", "cardio", "train"},
        "study": {"read", "learn", "exam", "course", "notes", "revision"},
        "bug": {"fix", "error", "issue", "broken", "crash", "debug"},
        "meeting": {"call", "sync", "review", "standup", "chat"},
        "buy": {"shop", "order", "purchase", "groceries"},
    }
    expanded = set(keywords)
    for kw in keywords:
        for group in synonyms.values():
            if kw in group or kw in synonyms:
                expanded.update(group)

    scored = []
    for t in tasks:
        haystack = f"{t.title} {t.description} {t.tags}".lower()
        s = keyword_score(t) + sum(2 for term in expanded if term in haystack)
        if s > 0:
            scored.append((s, t))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [t for _, t in scored]