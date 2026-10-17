"""
deid.py
-------
Removes direct identifiers from text before it is sent to an external AI service
(Google Gemini). The AI only needs the clinical content -- symptoms, history,
medicines, lab values, age and sex -- not who the patient is.

What is removed:
  * the patient's own name (each part of it, and the full name)
  * the patient's contact number, and any other phone-like number (10+ digits)
  * email addresses
  * Aadhaar-like 12-digit numbers and PAN-like IDs
  * values on identifier lines in lab reports: Patient / Name, Sample ID, Lab No,
    UHID, MRN, Reg. No, Referred by, Address, Phone/Mobile, Barcode ...

Lab values, units, reference ranges and dates are kept so the AI can still compare
reports over time. This is a best-effort filter, not a guarantee: free text can
contain identifiers in unexpected forms, so production use still needs a data
processing agreement with the AI provider.
"""

import re

REDACTED = "[redacted]"

# Identifier labels commonly printed on Indian lab reports; the value after the label is removed.
_LABEL_LINE = re.compile(
    r"(?im)(?:^|(?<=\s))(?P<label>(?:patient(?:'s)?\s*name|patient|name|pt\.?\s*name|sample\s*(?:id|no\.?)|lab\s*(?:id|no\.?)"
    r"|uhid|mrn|ip\s*no\.?|op\s*no\.?|reg(?:istration)?\.?\s*no\.?|referred\s*by|ref\.?\s*by|ref\.?\s*doctor|consultant"
    r"|address|phone|mobile|contact|email|barcode|accession\s*no\.?|aadhaar|abha(?:\s*(?:no|id|number))?)\s*[:\-]\s*)"
    r"(?P<value>[^\n]*?)(?=\s+(?:age|sex|gender|date|report\s*date|sample|referred)\b|$)"
)
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
_PHONE = re.compile(r"(?<![\d.])(?:\+?91[\s-]?)?(?:\d[\s-]?){9}\d(?![\d.])")  # 10+ digit numbers
_AADHAAR = re.compile(r"(?<!\d)\d{4}[\s-]?\d{4}[\s-]?\d{4}(?!\d)")
_PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")


def _name_parts(full_name: str) -> list[str]:
    parts = [p for p in re.split(r"[\s.,]+", full_name or "") if len(p) >= 3]
    # Longest first so "Asha Rao" is removed before "Rao"
    return sorted(set(parts + ([full_name.strip()] if full_name and full_name.strip() else [])), key=len, reverse=True)


def deidentify(text: str, full_name: str = "", contact_number: str = "") -> str:
    if not text:
        return text or ""
    out = _LABEL_LINE.sub(lambda m: m.group("label") + REDACTED if m.group("value").strip() else m.group(0), text)
    out = _EMAIL.sub(REDACTED, out)
    out = _AADHAAR.sub(REDACTED, out)
    out = _PHONE.sub(REDACTED, out)
    out = _PAN.sub(REDACTED, out)
    digits = re.sub(r"\D", "", contact_number or "")
    if len(digits) >= 5:
        out = re.sub(r"[\s-]?".join(re.escape(d) for d in digits), REDACTED, out)
    for part in _name_parts(full_name):
        # letter boundaries (not \b) so names inside file names like "asha_rao_cbc.pdf" are caught too
        out = re.sub(rf"(?i)(?<![a-z]){re.escape(part)}(?![a-z])", REDACTED, out)
    return out
