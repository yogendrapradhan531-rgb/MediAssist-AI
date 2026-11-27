"""
triage.py
---------
Decides which specialty's doctors see a new patient case.

This is a transparent keyword matcher, NOT an AI: it looks only at the symptoms text, and the rule
that fired is stored with the patient (routing_reason) so it can be audited. A patient may pick a
department themselves, and any doctor with access (or an admin) can transfer the case.
"""

import re

DEFAULT_SPECIALTY = "General Medicine"

SPECIALTIES = [
    "General Medicine", "Gastroenterology", "Cardiology", "Neurology", "Pulmonology", "ENT",
    "Dermatology", "Orthopedics", "Gynecology", "Urology", "Psychiatry", "Endocrinology",
    "Ophthalmology", "Dentistry", "Pediatrics",
]

# Alternative spellings / job titles people type for a doctor's specialization.
_ALIASES = {
    "gastroenterologist": "Gastroenterology", "gastro": "Gastroenterology", "cardiologist": "Cardiology",
    "neurologist": "Neurology", "pulmonologist": "Pulmonology", "chest physician": "Pulmonology",
    "ent specialist": "ENT", "otolaryngology": "ENT", "dermatologist": "Dermatology",
    "orthopaedics": "Orthopedics", "orthopaedic": "Orthopedics", "orthopedic": "Orthopedics",
    "gynaecology": "Gynecology", "gynecologist": "Gynecology", "gynaecologist": "Gynecology", "obgyn": "Gynecology",
    "urologist": "Urology", "psychiatrist": "Psychiatry", "endocrinologist": "Endocrinology",
    "ophthalmologist": "Ophthalmology", "dentist": "Dentistry", "pediatrician": "Pediatrics",
    "paediatrics": "Pediatrics", "paediatrician": "Pediatrics", "general physician": "General Medicine",
    "general practitioner": "General Medicine", "gp": "General Medicine", "internal medicine": "General Medicine",
    # Everyday words people type instead of the official department name (e.g. "Skin" for a skin doctor).
    "general": "General Medicine", "general medicine": "General Medicine", "physician": "General Medicine",
    "stomach": "Gastroenterology", "gastroenterologist": "Gastroenterology", "gi": "Gastroenterology",
    "heart": "Cardiology", "cardio": "Cardiology", "brain": "Neurology", "neuro": "Neurology",
    "lungs": "Pulmonology", "chest": "Pulmonology", "respiratory": "Pulmonology",
    "ear nose throat": "ENT", "ear, nose and throat": "ENT", "ear nose and throat": "ENT", "otorhinolaryngology": "ENT",
    "skin": "Dermatology", "skin specialist": "Dermatology", "skin doctor": "Dermatology", "derma": "Dermatology",
    "bone": "Orthopedics", "bones": "Orthopedics", "ortho": "Orthopedics", "joints": "Orthopedics",
    "women": "Gynecology", "womens health": "Gynecology", "women's health": "Gynecology", "obstetrics": "Gynecology",
    "gynecology and obstetrics": "Gynecology", "obstetrics and gynecology": "Gynecology", "ob/gyn": "Gynecology",
    "kidney": "Urology", "nephrology": "Urology", "mental health": "Psychiatry", "psychology": "Psychiatry",
    "diabetes": "Endocrinology", "diabetologist": "Endocrinology", "thyroid": "Endocrinology",
    "eye": "Ophthalmology", "eyes": "Ophthalmology", "eye specialist": "Ophthalmology",
    "dental": "Dentistry", "teeth": "Dentistry", "child": "Pediatrics", "children": "Pediatrics", "kids": "Pediatrics",
}

# Symptom patterns per specialty (regexes on lower-case text).
_KEYWORDS = {
    "Gastroenterology": [r"stomach", r"abdom", r"belly", r"vomit", r"nausea", r"diarrh", r"constipat", r"acidity",
                         r"heartburn", r"indigestion", r"bloating", r"loose motion", r"gastric", r"jaundice"],
    "Cardiology": [r"chest pain", r"palpitation", r"\bheart\b", r"blood pressure", r"\bbp\b"],
    "Neurology": [r"migraine", r"seizure", r"convuls", r"dizz", r"numbness", r"tingling", r"tremor", r"paraly",
                  r"memory loss", r"headache"],
    "Pulmonology": [r"cough", r"wheez", r"breathless", r"shortness of breath", r"breathing", r"asthma"],
    "ENT": [r"\bear\b", r"earache", r"hearing", r"\bnose\b", r"nasal", r"sinus", r"throat", r"tonsil"],
    "Dermatology": [r"rash", r"\bitch", r"\bskin\b", r"acne", r"eczema", r"hives", r"\bboil"],
    "Orthopedics": [r"joint", r"\bknee", r"back pain", r"fracture", r"sprain", r"\bbone", r"shoulder", r"neck pain", r"muscle"],
    "Gynecology": [r"period", r"menstrua", r"pregnan", r"vaginal", r"pelvic", r"pcos"],
    "Urology": [r"urin", r"kidney stone", r"prostate", r"micturition"],
    "Psychiatry": [r"anxiety", r"depress", r"low mood", r"insomnia", r"trouble sleeping", r"panic", r"stress"],
    "Endocrinology": [r"diabetes", r"thyroid", r"blood sugar", r"weight gain", r"weight loss"],
    "Ophthalmology": [r"\beye", r"vision", r"blurred"],
    "Dentistry": [r"tooth", r"teeth", r"\bgum", r"mouth", r"dental", r"\bjaw"],
    "General Medicine": [r"fever", r"\bcold\b", r"\bflu\b", r"body ache", r"body pain", r"weakness", r"fatigue", r"tired"],
}


_CANONICAL_LOOKUP = {**{name.lower(): name for name in SPECIALTIES}, **_ALIASES}
_COMPILED_KEYWORDS = {
    specialty: tuple(re.compile(p) for p in patterns)
    for specialty, patterns in _KEYWORDS.items()
}


def normalize_specialty(value: str | None) -> str | None:
    """Maps free text to a canonical specialty name, or None if it isn't one."""
    v = " ".join((value or "").strip().lower().split())  # trims and collapses repeated spaces
    if not v:
        return None
    return _CANONICAL_LOOKUP.get(v)


def route(symptoms: str, gender: str = "", chosen: str | None = None) -> tuple[str, str]:
    """Returns (specialty, reason). A valid patient choice wins; otherwise the symptoms decide."""
    picked = normalize_specialty(chosen)
    if picked:
        return picked, "Chosen by the patient"

    text = (symptoms or "").lower()
    scores = {}
    for specialty, patterns in _COMPILED_KEYWORDS.items():
        if specialty == "Gynecology" and gender == "Male":
            continue
        hits = sum(1 for p in patterns if p.search(text))
        if hits:
            scores[specialty] = hits
    if not scores:
        return DEFAULT_SPECIALTY, "No specific body system recognised in the symptoms; sent to General Medicine"
    best = max(scores.values())
    winners = sorted(s for s, n in scores.items() if n == best)
    if len(winners) == 1:
        return winners[0], f"Symptoms matched {winners[0]}"
    return DEFAULT_SPECIALTY, f"Symptoms span several areas ({', '.join(winners)}); sent to General Medicine"
