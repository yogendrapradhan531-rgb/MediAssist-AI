"""
ocr_benchmark.py -- exact-number accuracy of OCR engines on SYNTHETIC lab reports.

    python ocr_benchmark.py --n 30 --engines tesseract
    python ocr_benchmark.py --n 30 --engines tesseract apple_vision     # apple_vision needs a Mac

Reports are drawn with known values, then degraded (rotation, blur, noise, low resolution, JPEG
compression) to imitate phone photos. A value counts as correct only if the exact string
appears on the same line as its test name. These are NOT real reports: results show relative
engine robustness, not clinical accuracy. Replace/extend with real, consented, de-identified
reports (or the NHANES generator in ../testing) for a paper.
"""

import argparse
import csv
import difflib
import io
import os
import random
import re
import sys
from collections import defaultdict

from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend")))

TESTS = [  # name, unit, low, high, decimals
    ("HbA1c", "%", 4.0, 12.0, 1), ("Glucose (Fasting)", "mg/dL", 60, 300, 0),
    ("Creatinine", "mg/dL", 0.4, 4.0, 2), ("Hemoglobin", "g/dL", 6.0, 17.0, 1),
    ("Total Cholesterol", "mg/dL", 120, 320, 0), ("Potassium", "mmol/L", 3.0, 6.0, 1),
    ("Triglycerides", "mg/dL", 50, 500, 0), ("Uric Acid", "mg/dL", 2.0, 10.0, 1),
]
DEGRADATIONS = ["clean", "rotate", "blur", "noise", "lowres", "jpeg"]
FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/Library/Fonts/Arial.ttf", "C:/Windows/Fonts/arial.ttf"]


def _font(size):
    for p in FONTS:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size)


def make_report(rng: random.Random):
    """Returns (PIL image, {test name: expected value string})."""
    chosen = rng.sample(TESTS, rng.randint(5, len(TESTS)))
    img = Image.new("RGB", (1100, 140 + 70 * len(chosen)), "white")
    d = ImageDraw.Draw(img)
    d.text((40, 30), "CITY DIAGNOSTIC LABORATORY - Synthetic report", fill="black", font=_font(32))
    expected = {}
    for i, (name, unit, lo, hi, dec) in enumerate(chosen):
        value = f"{rng.uniform(lo, hi):.{dec}f}"
        expected[name] = value
        y = 110 + 70 * i
        d.text((40, y), name, fill="black", font=_font(30))
        d.text((520, y), value, fill="black", font=_font(30))
        d.text((660, y), unit, fill="black", font=_font(30))
        d.text((860, y), f"({lo}-{hi})", fill="gray", font=_font(26))
    return img, expected


def degrade(img: Image.Image, kind: str, rng: random.Random) -> bytes:
    fmt = "PNG"
    img = img.copy()  # never modify the original: it is reused for every condition
    if kind == "rotate":
        img = img.rotate(rng.uniform(-4, 4), expand=True, fillcolor="white")
    elif kind == "blur":
        img = img.filter(ImageFilter.GaussianBlur(1.6))
    elif kind == "noise":
        px = img.load()
        for _ in range(img.width * img.height // 25):
            x, y = rng.randrange(img.width), rng.randrange(img.height)
            v = rng.randrange(256)
            px[x, y] = (v, v, v)
    elif kind == "lowres":
        img = img.resize((img.width // 2, img.height // 2)).resize(img.size)
    elif kind == "jpeg":
        fmt = "JPEG"
    buf = io.BytesIO()
    img.save(buf, fmt, quality=25) if fmt == "JPEG" else img.save(buf, fmt)
    return buf.getvalue()


def _name_matches(line: str, name: str) -> bool:
    """Tolerates small misreads of the test name (e.g. HbA1c read as HbAlc)."""
    key = name.lower().split(" (")[0]
    return difflib.SequenceMatcher(None, line[: len(key)], key).ratio() >= 0.75 or key in line


def score(text: str, expected: dict[str, str]) -> tuple[int, int]:
    """(# values found exactly on the line of their test name, # expected)."""
    lines = text.lower().splitlines()
    hits = 0
    for name, value in expected.items():
        pattern = re.compile(r"(?<![\d.])" + re.escape(value) + r"(?![\d])")
        if any(_name_matches(line, name) and pattern.search(line) for line in lines):
            hits += 1
    return hits, len(expected)


# ---- engines: name -> function(image_bytes) -> text ----------------------------------
def tesseract(image_bytes: bytes) -> str:
    import ocr_service  # the project's own pipeline (preprocessing + PyTesseract)
    return ocr_service.extract_text("report.png", image_bytes)


def tesseract_median(image_bytes: bytes) -> str:
    """Same pipeline with a 3x3 median filter first (removes speckle noise). Experiment only."""
    img = Image.open(io.BytesIO(image_bytes)).convert("L").filter(ImageFilter.MedianFilter(3))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return tesseract(buf.getvalue())


def apple_vision(image_bytes: bytes) -> str:
    """Apple Vision through PyObjC (macOS only). Not tested in the build environment."""
    if sys.platform != "darwin":
        raise RuntimeError("apple_vision needs macOS (pip install pyobjc-framework-Vision)")
    import objc
    import Vision
    from Foundation import NSData

    with objc.autorelease_pool():
        data = NSData.dataWithBytes_length_(image_bytes, len(image_bytes))
        handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(data, None)
        req = Vision.VNRecognizeTextRequest.alloc().init()
        req.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
        req.setUsesLanguageCorrection_(False)
        ok, err = handler.performRequests_error_([req], None)
        if not ok:
            raise RuntimeError(str(err))
        boxes = []
        for ob in req.results() or []:
            c = ob.topCandidates_(1)
            if c:
                f = ob.boundingBox()
                boxes.append((f.origin.x, f.origin.y, f.size.height, str(c[0].string())))
    rows = []
    for b in sorted(boxes, key=lambda b: -(b[1] + b[2] / 2)):
        mid = b[1] + b[2] / 2
        for row in rows:
            if abs(mid - (row[0][1] + row[0][2] / 2)) < 0.6 * max(b[2], row[0][2]):
                row.append(b)
                break
        else:
            rows.append([b])
    return "\n".join("  ".join(x[3] for x in sorted(r, key=lambda x: x[0])) for r in rows)


ENGINES = {"tesseract": tesseract, "tesseract_median": tesseract_median, "apple_vision": apple_vision}


def run(n: int, seed: int, engines: list[str]) -> dict:
    rng = random.Random(seed)
    totals = defaultdict(lambda: [0, 0])  # (engine, degradation) -> [hits, expected]
    errors = {}
    for _ in range(n):
        img, expected = make_report(rng)
        for kind in DEGRADATIONS:
            data = degrade(img, kind, rng)
            for eng in engines:
                if eng in errors:
                    continue
                try:
                    hits, total = score(ENGINES[eng](data), expected)
                except Exception as e:  # engine unavailable on this machine
                    errors[eng] = str(e)
                    continue
                totals[(eng, kind)][0] += hits
                totals[(eng, kind)][1] += total
    return {"totals": dict(totals), "errors": errors}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--engines", nargs="+", default=["tesseract"], choices=list(ENGINES))
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "results"))
    a = ap.parse_args()
    res = run(a.n, a.seed, a.engines)
    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, "ocr_benchmark.csv")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["engine", "condition", "values_correct", "values_total", "accuracy"])
        for (eng, kind), (h, t) in sorted(res["totals"].items()):
            w.writerow([eng, kind, h, t, round(h / t, 4) if t else ""])
            print(f"{eng:13s} {kind:7s} {h}/{t}  {100 * h / t:5.1f}%")
    for eng, msg in res["errors"].items():
        print(f"{eng}: skipped ({msg})")
    print(f"wrote {path}")
