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

Matching works on free text: a suggestion like "Ibuprofen 400 mg twice
daily" or a current-medication entry like "Ecosprin 75mg" is mapped to
its generic name, so the checks still fire when the AI (or the patient)
adds doses, frequencies or brand names.
"""

import re

# Generic name -> words that refer to it (generic names, common spellings,
# and a few common Indian/US brand names). A combination brand can map to
# several generics (e.g. Combiflam = ibuprofen + paracetamol).
DRUG_ALIASES: dict[str, set[str]] = {
    "ibuprofen": {"ibuprofen", "advil", "motrin", "brufen", "combiflam"},
    "aspirin": {"aspirin", "acetylsalicylic acid", "ecosprin", "disprin"},
    "warfarin": {"warfarin", "coumadin"},
    "naproxen": {"naproxen", "aleve", "naprosyn"},
    "paracetamol": {"paracetamol", "acetaminophen", "tylenol", "crocin", "dolo", "calpol", "combiflam"},
    "metformin": {"metformin", "glucophage", "glycomet"},
}

INTERACTIONS: dict[str, set[str]] = {
    "ibuprofen": {"warfarin", "aspirin", "naproxen"},
    "aspirin": {"ibuprofen", "warfarin", "naproxen"},
    "warfarin": {"ibuprofen", "aspirin", "naproxen"},
    "naproxen": {"ibuprofen", "aspirin", "warfarin"},
    "metformin": {"alcohol"},
}

# Condition label -> (regex that finds it in the history text, drugs it may contraindicate)
HISTORY_CONTRAINDICATIONS: dict[str, tuple[str, set[str]]] = {
    "kidney disease": (r"kidney|renal|\bckd\b", {"ibuprofen", "naproxen", "aspirin"}),
    "asthma": (r"asthma", {"aspirin", "ibuprofen"}),
    "ulcer / GI bleeding": (r"ulcer|gastritis|gi bleed", {"ibuprofen", "aspirin", "naproxen"}),
    "liver disease": (r"liver|hepat|cirrhosis", {"paracetamol"}),
    "pregnancy": (r"pregnan", {"ibuprofen", "aspirin", "warfarin"}),
}

_ALIAS_PATTERNS = [
    (generic, re.compile(r"\b" + re.escape(alias) + r"\b"))
    for generic, aliases in DRUG_ALIASES.items()
    for alias in aliases
]
_ALCOHOL_PATTERN = re.compile(r"\balcohol\b|\bethanol\b")


def extract_drugs(text: str) -> set[str]:
    """Return the generic names of every known drug mentioned anywhere in `text`."""
    lowered = (text or "").lower()
    return {generic for generic, pattern in _ALIAS_PATTERNS if pattern.search(lowered)}


def screen_draft(current_medications: str, medical_history: str, suggested_medications: list[str]) -> list[str]:
    flags: list[str] = []
    history_text = (medical_history or "").lower()

    current = extract_drugs(current_medications)
    if _ALCOHOL_PATTERN.search((current_medications or "").lower() + " " + history_text):
        current.add("alcohol")

    # generic name -> the suggestion text it came from (for readable flags)
    suggested: dict[str, str] = {}
    for item in suggested_medications:
        for generic in extract_drugs(item):
            suggested.setdefault(generic, item.strip())

    for generic, original in sorted(suggested.items()):
        for conflict in sorted(INTERACTIONS.get(generic, set()) & current):
            flags.append(
                f"Possible interaction: suggested '{original}' ({generic}) conflicts with "
                f"current medication/intake '{conflict}'."
            )
        if generic in current:
            flags.append(
                f"Duplicate therapy: suggested '{original}' ({generic}) is already in the patient's current medications."
            )

    for condition, (pattern, risky_drugs) in HISTORY_CONTRAINDICATIONS.items():
        if re.search(pattern, history_text):
            for generic in sorted(set(suggested) & risky_drugs):
                flags.append(
                    f"History flag: patient history mentions {condition}, which may contraindicate "
                    f"'{suggested[generic]}' ({generic})."
                )

    return flags
