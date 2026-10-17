"""
ai_service.py
-------------
Generates the AI's DRAFT suggestions for a patient (Phase 2). Two modes:
  1. GEMINI_API_KEY set  -> calls Google's Gemini API for a real draft.
  2. No key set          -> falls back to a clearly-labeled MOCK generator
                             so the whole pipeline still runs end-to-end
                             for development/demo purposes.

The mock generator is NOT medical advice -- it's a keyword-based stand-in
so you can test/demo the architecture without needing an API key yet.
"""

import os
import json
import re
import time
import requests

from diet_planner import build_diet_plan, format_diet_plan

# Google retires and restricts Gemini model IDs over time (gemini-1.5-flash is gone, and
# gemini-2.5-flash returns 404 for new API keys). So:
#   1. use GEMINI_MODEL if set, otherwise Google's "latest Flash" alias;
#   2. if that model 404s, ask the API which models this key can use and pick the newest
#      general-purpose Flash model automatically (remembered until the server restarts).
DEFAULT_GEMINI_MODEL = "gemini-flash-latest"
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

_discovered_model: str | None = None
_SKIP_VARIANTS = ("lite", "tts", "image", "live", "audio", "preview", "exp", "thinking", "embedding", "latest")


def _version_key(model_id: str) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", model_id))


def _list_flash_models(api_key: str) -> list[str]:
    """Flash models this key can call with generateContent: newest general-purpose first, then Lite."""
    try:
        resp = requests.get(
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
    return plain + lite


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


def _mock_draft(symptoms: str, medical_history: str, current_medications: str, lab_text: str = "",
                age: int | None = None, sex: str | None = None) -> dict:
    s = (symptoms or "").lower()
    lab = (lab_text or "").lower()

    diagnosis_bits, meds, diet = [], [], []

    if any(w in s for w in ["fever", "temperature"]):
        diagnosis_bits.append("possible viral or bacterial infection given reported fever")
        meds.append("Paracetamol")
        diet.append("Increase fluid intake with light, easily digestible meals")
    if any(w in s for w in ["cough", "cold", "running nose", "runny nose", "throat"]):
        diagnosis_bits.append("upper respiratory tract symptoms")
        meds.append("Cetirizine")
        diet.append("Warm fluids (soup, herbal tea) and avoid cold beverages")
    if any(w in s for w in ["headache", "migraine"]):
        diagnosis_bits.append("tension-type or migraine-pattern headache")
        meds.append("Ibuprofen")
        diet.append("Stay hydrated and keep a regular sleep schedule")
    if any(w in s for w in ["pain", "ache", "sore"]):
        diagnosis_bits.append("localized pain requiring further evaluation")
        meds.append("Paracetamol")

    lab_note = ""
    if lab.strip():
        if "glucose" in lab or "sugar" in lab:
            diagnosis_bits.append("lab report mentions glucose/sugar levels -- consider metabolic evaluation")
            diet.append("Reduce refined sugar intake pending doctor review of glucose levels")
        if re.search(r"\bhb\b|hemoglobin|haemoglobin", lab):
            diagnosis_bits.append("lab report references hemoglobin -- consider anemia screening")
        count = lab.count(" lab report, ")
        lab_note = f" {count or 1} lab report(s) were included in this draft's context."
        if "previous lab report" in lab and "current lab report" in lab:
            lab_note += " Previous and current reports are both available -- compare values for trends."

    if not diagnosis_bits:
        diagnosis_bits.append("symptoms require further in-person clinical evaluation")
    if not meds:
        meds.append("No specific medication suggested from symptoms alone")
    if not diet:
        diet.append("General balanced diet with adequate hydration and rest")

    notes = (
        "DRAFT (mock generator, not a real clinical judgment): Patient presents with "
        f"reported symptoms suggesting {', '.join(diagnosis_bits)}."
        f"{lab_note} "
        "Recommend doctor confirm with in-person examination before finalizing."
    )

    return {
        "diagnosis_notes": notes,
        "medication_suggestions": list(dict.fromkeys(meds)),  # de-duplicate, keep order
        "diet_suggestions": list(dict.fromkeys(diet)),
        # Detailed dietitian-style plan from history, medicines, symptoms and lab values
        "diet_text": format_diet_plan(
            build_diet_plan(symptoms, medical_history, current_medications, lab_text, age, sex)
        ),
        "source": "mock",
    }


def _as_str_list(value) -> list[str]:
    if isinstance(value, str):
        value = [v for v in re.split(r"[,;\n]", value)]
    if not isinstance(value, list):
        return []
    return [str(v).strip() for v in value if str(v).strip()]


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
    global _discovered_model
    model = _discovered_model or os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL

    def call(model_id: str):
        return requests.post(
            f"{GEMINI_BASE_URL}/{model_id}:generateContent",
            # Key goes in a header, not the URL, so it can't leak into error messages or logs.
            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json"},
            },
            timeout=60,
        )

    def call_with_retry(model_id: str, retries: int = 2):
        resp = call(model_id)
        for attempt in range(retries):
            if resp.status_code not in _TRANSIENT:
                break
            time.sleep(2 * (attempt + 1))  # 2s, then 4s
            resp = call(model_id)
        return resp

    resp = call_with_retry(model)
    if resp.status_code == 404 or resp.status_code in _TRANSIENT:
        # 404: model not available to this key. 5xx: model overloaded. Either way, try other
        # Flash models this key can use.
        missing = resp.status_code == 404
        alternates = [m for m in _list_flash_models(api_key) if m != model][:_MAX_ALTERNATE_MODELS]
        for alt in alternates:
            alt_resp = call_with_retry(alt, retries=1)
            if alt_resp.status_code == 200:
                resp, model = alt_resp, alt
                if missing:
                    _discovered_model = alt  # remember permanently-working model (not for busy errors)
                break
    if resp.status_code != 200:
        raise RuntimeError(_explain_status(resp.status_code, model, _google_message(resp, api_key)))
    data = resp.json()
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("Gemini response was not a JSON object")
    plan = parsed.get("diet_plan")
    diet_text = format_diet_plan(plan) if isinstance(plan, dict) else ""
    if not diet_text:
        # Gemini skipped the plan: fall back to the rule-based dietitian plan
        diet_text = format_diet_plan(
            build_diet_plan(symptoms, medical_history, current_medications, lab_text, age, sex)
        )
    return {
        "diagnosis_notes": str(parsed.get("diagnosis_notes", "")).strip(),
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
        return "Gemini: GEMINI_API_KEY not set -- AI drafts will use the offline mock generator."
    return f"Gemini: API key found (ending ...{key[-4:]}); drafts will use Gemini."


def check_gemini() -> dict:
    """One tiny real call, so the doctor dashboard can show whether Gemini works."""
    key = _api_key()
    if not key:
        return {"configured": False, "ok": False, "detail": "GEMINI_API_KEY is not set on the server."}
    try:
        _gemini_draft(key, "test call: mild headache", "", "")
        model = _discovered_model or os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL
        return {"configured": True, "ok": True, "model": model, "detail": f"Gemini is answering (model: {model})."}
    except Exception as e:
        reason = str(e) if isinstance(e, RuntimeError) else type(e).__name__
        return {"configured": True, "ok": False, "detail": reason}


def generate_draft(symptoms: str, medical_history: str, current_medications: str, lab_text: str = "",
                   age: int | None = None, sex: str | None = None) -> dict:
    api_key = _api_key()
    if api_key:
        try:
            return _gemini_draft(api_key, symptoms, medical_history, current_medications, lab_text, age, sex)
        except Exception as e:
            # Only the error type/summary is recorded -- never the request URL or key.
            reason = str(e) if isinstance(e, RuntimeError) else type(e).__name__
            fallback = _mock_draft(symptoms, medical_history, current_medications, lab_text, age, sex)
            fallback["diagnosis_notes"] = f"[Gemini call failed ({reason}); mock draft used] " + fallback["diagnosis_notes"]
            return fallback
    return _mock_draft(symptoms, medical_history, current_medications, lab_text, age, sex)
