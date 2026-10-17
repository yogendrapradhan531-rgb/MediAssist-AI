"""
lab_context.py
--------------
Turns all of a patient's OCR'd lab reports into one labelled block of text
for the AI draft, oldest first, so the AI can compare previous and current
values (e.g. "HbA1c 7.9% in March -> 6.8% now").
"""

from datetime import date, datetime

MAX_CHARS_PER_REPORT = 4000
MAX_TOTAL_CHARS = 12000


def _report_day(report) -> date:
    if report.report_date:
        return report.report_date
    uploaded = report.uploaded_at
    if isinstance(uploaded, datetime):
        return uploaded.date()
    return date.today()


def build_lab_context(reports) -> str:
    """`reports` are LabReport rows (or anything with the same attributes)."""
    usable = [r for r in reports if (r.ocr_text or "").strip()]
    if not usable:
        return ""

    usable.sort(key=lambda r: (_report_day(r), r.report_type == "current", r.id or 0))

    blocks = []
    for r in usable:
        text = r.ocr_text.strip()
        if len(text) > MAX_CHARS_PER_REPORT:
            text = text[:MAX_CHARS_PER_REPORT] + "\n[...truncated]"
        when = f"dated {r.report_date.isoformat()}" if r.report_date else "date not given"
        kind = "CURRENT" if r.report_type == "current" else "PREVIOUS"
        blocks.append(f"--- {kind} lab report, {when} (file: {r.original_filename}) ---\n{text}")

    # If everything doesn't fit, keep the most recent reports.
    kept, total = [], 0
    for block in reversed(blocks):
        if kept and total + len(block) > MAX_TOTAL_CHARS:
            break
        kept.append(block)
        total += len(block)
    kept.reverse()

    omitted = len(blocks) - len(kept)
    header = f"[{omitted} older report(s) omitted for length]\n" if omitted else ""
    return header + "\n\n".join(kept)
