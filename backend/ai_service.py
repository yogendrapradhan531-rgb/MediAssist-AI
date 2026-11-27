"""
ai_service.py
-------------
Generates the AI's DRAFT suggestions for a patient (Phase 2) by calling Google's Gemini API.

There is deliberately NO fallback content. If Gemini is not configured, fails, or returns an
incomplete answer, generate_draft() raises AIUnavailableError and the doctor sees the reason.
A canned or keyword-based draft that looks like AI output is worse than no draft in a clinical
setting, because a busy reviewer may trust it.
"""

import hashlib
import json
import os
import re
import threading
import time
import requests

from diet_planner import format_diet_plan

# Google retires and restricts Gemini model IDs over time (gemini-1.5-flash is gone, and
# gemini-2.5-flash returns 404 for new API keys). So:
#   1. use GEMINI_MODEL if set, otherwise Google's "latest Flash" alias;
#   2. if that model 404s, ask the API which models this key can use and pick the newest
#      general-purpose Flash model automatically (remembered until the server restarts).
DEFAULT_GEMINI_MODEL = "gemini-flash-latest"
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

_SKIP_VARIANTS = ("lite", "tts", "image", "live", "audio", "preview", "exp", "thinking", "embedding", "latest")
_MARKDOWN_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$")
_NUMBER_RE = re.compile(r"\d+")

_ORIG_REQUESTS_GET = requests.get
_ORIG_REQUESTS_POST = requests.post
_http_local = threading.local()

_state_lock = threading.Lock()
_discovered_models: dict[tuple[str, str], str] = {}
_models_cache: dict[str, tuple[float, list[str]]] = {}
_health_cache: dict[tuple[str, str], tuple[float, dict]] = {}
_MODEL_LIST_TTL_SECONDS = 300.0
_HEALTH_TTL_SECONDS = 60.0


def _session() -> requests.Session:
    s = getattr(_http_local, "session", None)
    if s is None:
        s = requests.Session()
        _http_local.session = s
    return s


def _http_get(url: str, **kwargs):
    # Preserve compatibility when tests monkeypatch ai_service.requests.get.
    if requests.get is not _ORIG_REQUESTS_GET:
        return requests.get(url, **kwargs)
    return _session().get(url, **kwargs)


def _http_post(url: str, **kwargs):
    # Preserve compatibility when tests monkeypatch ai_service.requests.post.
    if requests.post is not _ORIG_REQUESTS_POST:
        return requests.post(url, **kwargs)
    return _session().post(url, **kwargs)


def _key_tag(api_key: str) -> str:
    return hashlib.sha256(api_key.encode()).hexdigest()[:16]


def _version_key(model_id: str) -> tuple:
    return tuple(int(n) for n in _NUMBER_RE.findall(model_id))


def _list_flash_models(api_key: str) -> list[str]:
    """Flash models this key can call with generateContent: newest general-purpose first, then Lite."""
    ktag = _key_tag(api_key)
    now = time.monotonic()
    if requests.get is _ORIG_REQUESTS_GET:
        with _state_lock:
            cached = _models_cache.get(ktag)
            if cached and now - cached[0] < _MODEL_LIST_TTL_SECONDS:
                return list(cached[1])
    try:
        resp = _http_get(
            GEMINI_BASE_URL, headers={"x-goog-api-key": api_key}, params={"pageSize": 1000}, timeout=15
        )
    except requests.RequestException:
        return []
    if resp.status_code != 200:
        return []
    usable = [
        m["name"].removeprefix("models/")
        for m in resp.json().get("models", [])
        if "generateContent" in m.get("supportedGenerationMethods", []) and "flash" in m.get("name", "")
    ]
    plain = sorted((m for m in usable if not any(v in m for v in _SKIP_VARIANTS)), key=_version_key, reverse=True)
    lite = sorted(
        (m for m in usable if "lite" in m and not any(v in m for v in ("tts", "image", "live", "audio", "embedding", "preview", "exp"))),
        key=_version_key,
        reverse=True,
    )
    ordered = plain + lite
    if requests.get is _ORIG_REQUESTS_GET:
        with _state_lock:
            _models_cache[ktag] = (now, ordered)
    return ordered


def _discover_flash_model(api_key: str) -> str | None:
    models = _list_flash_models(api_key)
    return models[0] if models else None


def _google_message(resp, api_key: str = "") -> str:
    """Google's own error text (e.g. 'API key not valid'), with the key redacted just in case."""
    try:
        msg = str(resp.json().get("error", {}).get("message", "")).strip()
    except Exception:
        msg = ""
    if api_key:
        msg = msg.replace(api_key, "[key]")
    return msg[:200]


def _explain_status(status: int, model: str, google_msg: str = "") -> str:
    hints = {
        400: "bad request or invalid API key",
        401: "API key rejected -- it is not a valid Gemini API key from Google AI Studio",
        403: "API key invalid or Gemini API not enabled for it",
        404: f"model '{model}' isn't available to this key",
        429: "rate limit / free-tier quota reached, try again later",
        500: "Google server error, try Regenerate again in a minute",
        503: "Google's AI servers are busy right now, try Regenerate again in a minute",
        504: "Google took too long to answer, try again",
    }
    text = f"Gemini API returned HTTP {status} ({hints.get(status, 'server error')})"
    return f"{text}. Google says: {google_msg}" if google_msg else text


# Temporary Google-side failures worth retrying (503 = "model overloaded" is common at busy times)
_TRANSIENT = {500, 502, 503, 504}
_MAX_ALTERNATE_MODELS = 3


class AIUnavailableError(RuntimeError):
    """The AI draft could not be generated. The message is safe to show to the doctor."""


def _as_str_list(value) -> list[str]:
    if isinstance(value, str):
        value = [v for v in re.split(r"[,;\n]", value)]
    if not isinstance(value, list):
        return []
    return [str(v).strip() for v in value if str(v).strip()]


def _active_model(api_key: str) -> tuple[str, tuple[str, str]]:
    configured = os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL
    cache_key = (_key_tag(api_key), configured)
    with _state_lock:
        model = _discovered_models.get(cache_key) or configured
    return model, cache_key


def _post_with_fallback(api_key: str, body: dict, *, timeout: int, max_retries: int = 2) -> tuple[requests.Response, str]:
    model, cache_key = _active_model(api_key)
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}

    def call(model_id: str):
        return _http_post(f"{GEMINI_BASE_URL}/{model_id}:generateContent", headers=headers, json=body, timeout=timeout)

    def call_with_retry(model_id: str, retries: int):
        resp = call(model_id)
        for attempt in range(retries):
            if resp.status_code not in _TRANSIENT:
                break
            time.sleep(2 * (attempt + 1))  # 2s, then 4s
            resp = call(model_id)
        return resp

    resp = call_with_retry(model, max_retries)
    if resp.status_code == 404 or resp.status_code in _TRANSIENT:
        missing = resp.status_code == 404
        alternates = [m for m in _list_flash_models(api_key) if m != model][:_MAX_ALTERNATE_MODELS]
        for alt in alternates:
            alt_resp = call_with_retry(alt, min(1, max_retries))
            if alt_resp.status_code == 200:
                resp, model = alt_resp, alt
                if missing:
                    with _state_lock:
                        _discovered_models[cache_key] = alt
                break
    return resp, model


def _gemini_draft(api_key: str, symptoms: str, medical_history: str, current_medications: str, lab_text: str = "",
                  age: int | None = None, sex: str | None = None) -> dict:
    lab_section = (
        "\n\nLab reports (OCR-extracted text, oldest first; OCR may contain errors). Where the same "
        "test appears in a PREVIOUS and a CURRENT report, note whether it has improved or worsened "
        f"in diagnosis_notes:\n{lab_text}"
        if (lab_text or "").strip()
        else ""
    )
    prompt = f"""You are a clinical-note DRAFTING assistant. You never diagnose or prescribe
directly to a patient -- your output is only a draft for a licensed doctor to review, edit,
and approve. Given the intake details below, respond with STRICT JSON only, no markdown, in
this exact shape:
{{"diagnosis_notes": "...",
  "medication_suggestions": ["...", "..."],
  "diet_plan": {{
    "based_on": ["which conditions / lab values / medicines this plan responds to"],
    "avoid":  [{{"food": "specific foods or dishes", "reason": "short why"}}],
    "limit":  [{{"food": "...", "reason": "how much / how often"}}],
    "prefer": [{{"food": "...", "reason": "..."}}],
    "sample_day": [{{"meal": "Breakfast", "food": "..."}}, {{"meal": "Lunch", "food": "..."}}],
    "medicine_notes": ["food-medicine interactions for the patient's current medicines"],
    "tips": ["portions, timing, cooking methods, hydration"]
  }}}}
Each medication_suggestions entry must start with the generic drug name (dose/frequency may follow).

For diet_plan, write like a clinical dietitian: name SPECIFIC foods and dishes (not just "avoid sugar"),
give portions where useful, and tailor it to the history, current medicines and lab values (e.g. high
HbA1c/glucose, raised creatinine, high potassium, low hemoglobin, high cholesterol/triglycerides).
Resolve conflicts safely (e.g. do not recommend potassium-rich foods if potassium is high or kidney
function is reduced). Use foods commonly eaten in India (roti, dal, rice, millets, sabzi, curd) unless
the intake suggests another cuisine; mark non-vegetarian options. Aim for 5-8 items in avoid and prefer,
and a full sample day (early morning, breakfast, mid-morning, lunch, evening, dinner).

Patient: {age if age is not None else "age not given"} years, {sex or "sex not given"}
Patient symptoms: {symptoms}
Medical history: {medical_history or "None reported"}
Current medications: {current_medications or "None reported"}{lab_section}
"""
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }
    resp, model = _post_with_fallback(
        api_key, body, timeout=int(os.getenv("GEMINI_TIMEOUT", "150")), max_retries=2
    )
    if resp.status_code != 200:
        raise RuntimeError(_explain_status(resp.status_code, model, _google_message(resp, api_key)))
    data = resp.json()
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    text = _MARKDOWN_FENCE_RE.sub("", text.strip())
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise RuntimeError("Gemini response was not a JSON object")
    plan = parsed.get("diet_plan")
    diet_text = format_diet_plan(plan) if isinstance(plan, dict) else ""
    diagnosis_notes = str(parsed.get("diagnosis_notes", "")).strip()
    if not diet_text or not diagnosis_notes:
        # Never patch gaps with canned content: report that Gemini's answer was incomplete.
        raise RuntimeError("Gemini's answer was incomplete (missing diagnosis notes or diet plan)")
    return {
        "diagnosis_notes": diagnosis_notes,
        "medication_suggestions": _as_str_list(parsed.get("medication_suggestions")),
        "diet_suggestions": _as_str_list(parsed.get("diet_suggestions")),
        "diet_text": diet_text,
        "source": "gemini",
    }


def _api_key() -> str:
    # Tolerate stray spaces/quotes from copy-pasting the key
    return os.getenv("GEMINI_API_KEY", "").strip().strip('"').strip("'").strip()


def describe_gemini_setup() -> str:
    key = _api_key()
    if not key:
        return "Gemini: GEMINI_API_KEY not set -- draft generation is DISABLED until it is set."
    return f"Gemini: API key found (ending ...{key[-4:]}); drafts will use Gemini."


def _reason(e: Exception) -> str:
    # Only the error type/summary is recorded -- never the request URL or key.
    return str(e) if isinstance(e, RuntimeError) else type(e).__name__


def check_gemini(*, force: bool = False) -> dict:
    """One tiny real call, so the doctor dashboard can show whether Gemini works (cached briefly)."""
    key = _api_key()
    if not key:
        return {"configured": False, "ok": False, "detail": "GEMINI_API_KEY is not set on the server."}
    configured = os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL
    cache_key = (_key_tag(key), configured)
    now = time.monotonic()
    if not force and requests.post is _ORIG_REQUESTS_POST:
        with _state_lock:
            cached = _health_cache.get(cache_key)
            if cached and now - cached[0] < _HEALTH_TTL_SECONDS:
                return dict(cached[1])
    try:
        probe_body = {
            "contents": [{"parts": [{"text": "Reply with OK"}]}],
            "generationConfig": {"maxOutputTokens": 8},
        }
        resp, model = _post_with_fallback(key, probe_body, timeout=15, max_retries=0)
        if resp.status_code != 200:
            raise RuntimeError(_explain_status(resp.status_code, model, _google_message(resp, key)))
        parts = resp.json().get("candidates", [{}])[0].get("content", {}).get("parts", [])
        if not parts:
            raise RuntimeError("Gemini returned an empty probe response")
        result = {"configured": True, "ok": True, "model": model, "detail": f"Gemini is answering (model: {model})."}
        if requests.post is _ORIG_REQUESTS_POST:
            with _state_lock:
                _health_cache[cache_key] = (now, result)
        return result
    except Exception as e:
        return {"configured": True, "ok": False, "detail": _reason(e)}


def generate_draft(symptoms: str, medical_history: str, current_medications: str, lab_text: str = "",
                   age: int | None = None, sex: str | None = None) -> dict:
    api_key = _api_key()
    if not api_key:
        raise AIUnavailableError("The AI draft could not be generated: GEMINI_API_KEY is not set on the server.")
    try:
        return _gemini_draft(api_key, symptoms, medical_history, current_medications, lab_text, age, sex)
    except Exception as e:
        raise AIUnavailableError(f"The AI draft could not be generated: {_reason(e)}. Please try again.") from e
