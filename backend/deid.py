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


_NAME_SPLIT = re.compile(r"[\s.,]+")
_NON_DIGITS = re.compile(r"\D")


def _name_parts(full_name: str) -> list[str]:
    parts = [p for p in _NAME_SPLIT.split(full_name or "") if len(p) >= 3]
    stripped = (full_name or "").strip()
    if stripped:
        parts.append(stripped)
    # Longest first so "Asha Rao" is matched before "Asha" or "Rao"
    return sorted(set(parts), key=len, reverse=True)


def build_deidentifier(full_name: str = "", contact_number: str = ""):
    """Pre-compile patient-specific redaction regexes once per draft request (no global PII retention)."""
    digits = _NON_DIGITS.sub("", contact_number or "")
    phone_re = re.compile(r"[\s-]?".join(re.escape(d) for d in digits)) if len(digits) >= 5 else None
    parts = _name_parts(full_name)
    name_re = re.compile(rf"(?i)(?<![a-z])(?:{'|'.join(re.escape(p) for p in parts)})(?![a-z])") if parts else None

    def _clean(text: str) -> str:
        if not text:
            return text or ""
        out = _LABEL_LINE.sub(lambda m: m.group("label") + REDACTED if m.group("value").strip() else m.group(0), text)
        out = _EMAIL.sub(REDACTED, out)
        out = _AADHAAR.sub(REDACTED, out)
        out = _PHONE.sub(REDACTED, out)
        out = _PAN.sub(REDACTED, out)
        if phone_re is not None:
            out = phone_re.sub(REDACTED, out)
        if name_re is not None:
            out = name_re.sub(REDACTED, out)
        return out

    return _clean


def deidentify(text: str, full_name: str = "", contact_number: str = "") -> str:
    if not text:
        return text or ""
    return build_deidentifier(full_name, contact_number)(text)
