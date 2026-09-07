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
import requests

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "gemini-3.5-flash:generateContent"
)


def _mock_draft(symptoms: str, medical_history: str, current_medications: str, lab_text: str = "") -> dict:
    s = (symptoms or "").lower()
    lab = (lab_text or "").lower()

    diagnosis_bits, meds, diet = [], [], []

    if any(w in s for w in ["fever", "temperature"]):
        diagnosis_bits.append("possible viral or bacterial infection given reported fever")
        meds.append("Paracetamol")
        diet.append("Increase fluid intake; light, easily digestible meals")
    if any(w in s for w in ["cough", "cold", "running nose", "runny nose", "throat"]):
        diagnosis_bits.append("upper respiratory tract symptoms")
        meds.append("Cetirizine")
        diet.append("Warm fluids (soup, herbal tea); avoid cold beverages")
    if any(w in s for w in ["headache", "migraine"]):
        diagnosis_bits.append("tension-type or migraine-pattern headache")
        meds.append("Ibuprofen")
        diet.append("Stay hydrated; regular sleep schedule")
    if any(w in s for w in ["pain", "ache", "sore"]):
        diagnosis_bits.append("localized pain requiring further evaluation")
        meds.append("Paracetamol")

    lab_note = ""
    if lab.strip():
        if "glucose" in lab or "sugar" in lab:
            diagnosis_bits.append("lab report mentions glucose/sugar levels -- consider metabolic evaluation")
            diet.append("Reduce refined sugar intake pending doctor review of glucose levels")
        if "hemoglobin" in lab or "hb" in lab:
            diagnosis_bits.append("lab report references hemoglobin -- consider anemia screening")
        lab_note = " Lab report text was included in this draft's context."

    if not diagnosis_bits:
        diagnosis_bits.append("symptoms require further in-person clinical evaluation")
    if not meds:
        meds.append("No specific medication suggested from symptoms alone")
    if not diet:
        diet.append("General balanced diet; adequate hydration and rest")

    notes = (
        "DRAFT (mock generator, not a real clinical judgment): Patient presents with "
        f"reported symptoms suggesting {', '.join(diagnosis_bits)}."
        f"{lab_note} "
        "Recommend doctor confirm with in-person examination before finalizing."
    )

    return {
        "diagnosis_notes": notes,
        "medication_suggestions": meds,
        "diet_suggestions": diet,
        "source": "mock",
    }


def _gemini_draft(symptoms: str, medical_history: str, current_medications: str, lab_text: str = "") -> dict:
    lab_section = f"\nLab report (OCR-extracted): {lab_text}" if lab_text.strip() else ""
    prompt = f"""You are a clinical-note DRAFTING assistant. You never diagnose or prescribe
directly to a patient -- your output is only a draft for a licensed doctor to review, edit,
and approve. Given the intake details below, respond with STRICT JSON only, no markdown, in
this exact shape:
{{"diagnosis_notes": "...", "medication_suggestions": ["...","..."], "diet_suggestions": ["...","..."]}}

Patient symptoms: {symptoms}
Medical history: {medical_history or "None reported"}
Current medications: {current_medications or "None reported"}{lab_section}
"""
    resp = requests.post(
        f"{GEMINI_URL}?key={GEMINI_API_KEY}",
        json={"contents": [{"parts": [{"text": prompt}]}]},
        timeout=20,
    )
    resp.raise_for_status()
    data = resp.json()
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    text = re.sub(r"^```json\s*|\s*```$", "", text.strip())
    parsed = json.loads(text)
    parsed["source"] = "gemini"
    return parsed


def generate_draft(symptoms: str, medical_history: str, current_medications: str, lab_text: str = "") -> dict:
    if GEMINI_API_KEY:
        try:
            return _gemini_draft(symptoms, medical_history, current_medications, lab_text)
        except Exception as e:
            fallback = _mock_draft(symptoms, medical_history, current_medications, lab_text)
            fallback["diagnosis_notes"] = f"[Gemini call failed: {e}] " + fallback["diagnosis_notes"]
            return fallback
    return _mock_draft(symptoms, medical_history, current_medications, lab_text)
