"""
rule_engine.py
--------------
A deliberately simple, transparent, conditional-logic safety layer.

This is NOT a certified clinical decision tool -- it's a small, hardcoded
set of checks that demonstrates the architecture: every AI-drafted
medication suggestion gets screened against the patient's own current
medications and medical history BEFORE a doctor sees the draft. Real
deployment would replace/extend these tables with a vetted drug
interaction database.
"""

INTERACTIONS = {
    "ibuprofen": {"warfarin", "aspirin", "naproxen"},
    "aspirin": {"ibuprofen", "warfarin", "naproxen"},
    "warfarin": {"ibuprofen", "aspirin", "naproxen"},
    "naproxen": {"ibuprofen", "aspirin", "warfarin"},
    "metformin": {"alcohol"},
}

HISTORY_CONTRAINDICATIONS = {
    "kidney": {"ibuprofen", "naproxen", "aspirin"},
    "asthma": {"aspirin", "ibuprofen"},
    "ulcer": {"ibuprofen", "aspirin", "naproxen"},
    "liver": {"paracetamol", "acetaminophen"},
    "pregnan": {"ibuprofen", "aspirin", "warfarin"},
}


def _tokenize(text: str) -> set[str]:
    if not text:
        return set()
    return {t.strip().lower() for t in text.replace(";", ",").split(",") if t.strip()}


def screen_draft(current_medications: str, medical_history: str, suggested_medications: list[str]) -> list[str]:
    flags: list[str] = []
    current_meds = _tokenize(current_medications)
    history_text = (medical_history or "").lower()
    suggested = {m.strip().lower() for m in suggested_medications if m.strip()}

    for sugg in suggested:
        conflicts = INTERACTIONS.get(sugg, set()) & current_meds
        for c in conflicts:
            flags.append(f"Possible interaction: suggested '{sugg}' conflicts with current medication '{c}'.")

    for condition, risky_drugs in HISTORY_CONTRAINDICATIONS.items():
        if condition in history_text:
            hit = suggested & risky_drugs
            for drug in hit:
                flags.append(f"History flag: patient history mentions '{condition}', which may contraindicate '{drug}'.")

    return flags
