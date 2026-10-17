"""
make_nhanes_lab_reports.py
--------------------------
Builds lab-report images (PNG) from REAL, de-identified lab results published by the
US CDC's National Health and Nutrition Examination Survey (NHANES 2017-2018), so you
can test MediAssist's upload + OCR + AI drafting with real-world values.

NHANES is public-use data: participants are identified only by an anonymous number
(SEQN). The values are real; the report layout is made by this script, and every image
says so in its footer.

Usage (inside the backend venv, from this folder):
    pip install pandas
    python make_nhanes_lab_reports.py                 # 5 random adults
    python make_nhanes_lab_reports.py --count 10
    python make_nhanes_lab_reports.py --diabetic      # only HbA1c >= 6.5 %
    python make_nhanes_lab_reports.py --kidney        # only raised creatinine
    python make_nhanes_lab_reports.py --anemic        # only low hemoglobin

Output: ./nhanes_reports/*.png plus patients.csv (age/sex to type into the intake form).
Data source: https://wwwn.cdc.gov/nchs/nhanes/continuousnhanes/default.aspx?BeginYear=2017
"""

import argparse
import os
import random
import urllib.request

import pandas as pd
from PIL import Image, ImageDraw, ImageFont

BASE_URL = "https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2017/DataFiles/"
FILES = {
    "DEMO_J": ["RIAGENDR", "RIDAGEYR"],                              # sex (1=male, 2=female), age
    "GHB_J": ["LBXGH"],                                             # HbA1c %
    "BIOPRO_J": ["LBXSGL", "LBXSCR", "LBXSCH", "LBXSKSI", "LBXSTR"],  # glucose, creatinine, cholesterol, potassium, triglycerides
    "CBC_J": ["LBXHGB"],                                            # hemoglobin
}
HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "nhanes_cache")
OUT = os.path.join(HERE, "nhanes_reports")


def download():
    os.makedirs(CACHE, exist_ok=True)
    frames = []
    for name, cols in FILES.items():
        path = os.path.join(CACHE, f"{name}.xpt")
        if not os.path.exists(path):
            print(f"Downloading {name}.xpt from CDC ...")
            req = urllib.request.Request(BASE_URL + f"{name}.xpt", headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=120) as r, open(path, "wb") as f:
                f.write(r.read())
        frames.append(pd.read_sas(path, format="xport")[["SEQN"] + cols])
    df = frames[0]
    for f in frames[1:]:
        df = df.merge(f, on="SEQN", how="inner")
    return df.dropna()


def tests_for(row):
    male = int(row.RIAGENDR) == 1

    def flag(v, lo, hi):
        return "Low" if lo is not None and v < lo else "High" if hi is not None and v > hi else ""

    hb_lo, hb_hi = (13.5, 17.5) if male else (12.0, 15.5)
    cr_lo, cr_hi = (0.7, 1.3) if male else (0.6, 1.1)
    rows = [
        ("Glucose (Random, serum)", row.LBXSGL, "mg/dL", 70, 140, "70 - 140", 0),
        ("HbA1c", row.LBXGH, "%", None, 5.6, "4.0 - 5.6", 1),
        ("Hemoglobin", row.LBXHGB, "g/dL", hb_lo, hb_hi, f"{hb_lo} - {hb_hi}", 1),
        ("Serum Creatinine", row.LBXSCR, "mg/dL", cr_lo, cr_hi, f"{cr_lo} - {cr_hi}", 2),
        ("Total Cholesterol", row.LBXSCH, "mg/dL", None, 199, "< 200", 0),
        ("Triglycerides", row.LBXSTR, "mg/dL", None, 149, "< 150", 0),
        ("Potassium", row.LBXSKSI, "mmol/L", 3.5, 5.1, "3.5 - 5.1", 1),
    ]
    return [(name, f"{v:.{dp}f}", unit, rng, flag(v, lo, hi)) for name, v, unit, lo, hi, rng, dp in rows]


def font(bold, size):
    for name in (["arialbd.ttf", "DejaVuSans-Bold.ttf"] if bold else ["arial.ttf", "DejaVuSans.ttf"]):
        for folder in ("C:\\Windows\\Fonts", "/usr/share/fonts/truetype/dejavu", "/Library/Fonts", ""):
            try:
                return ImageFont.truetype(os.path.join(folder, name) if folder else name, size)
            except OSError:
                pass
    return ImageFont.load_default()


def render(path, seqn, age, sex, tests):
    W, H = 1240, 1240
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    reg, bold, small = font(False, 26), font(True, 26), font(False, 20)
    d.rectangle([0, 0, W, 130], fill=(20, 60, 120))
    d.text((60, 30), "NHANES TEST DATA REPORT", font=font(True, 40), fill="white")
    d.text((60, 85), "Real de-identified values from CDC NHANES 2017-2018 public data", font=small, fill=(220, 230, 245))
    y = 170
    d.text((60, y), "LABORATORY TEST REPORT", font=font(True, 32), fill="black")
    y += 70
    info = [("Participant", f"NHANES SEQN {seqn}"), ("Age / Sex", f"{age} / {sex}"), ("Survey", "2017-2018"), ("Referred by", "Self")]
    for i, (k, v) in enumerate(info):
        x = 60 if i % 2 == 0 else 660
        d.text((x, y), f"{k}: ", font=bold, fill="black")
        d.text((x + d.textlength(f"{k}: ", font=bold), y), v, font=reg, fill="black")
        if i % 2:
            y += 48
    y += 40
    cols = [60, 470, 640, 800, 1060]
    d.rectangle([40, y - 12, W - 40, y + 46], fill=(230, 236, 245))
    for x, h in zip(cols, ["Test", "Result", "Unit", "Reference Range", "Flag"]):
        d.text((x, y), h, font=bold, fill="black")
    y += 70
    for t in tests:
        for x, v in zip(cols, t):
            d.text((x, y), v, font=bold if (x == cols[1] and t[4]) else reg, fill=(180, 0, 0) if v in ("High", "Low") else "black")
        y += 60
        d.line([40, y - 14, W - 40, y - 14], fill=(215, 215, 215), width=1)
    y += 30
    d.text((60, y), "Reference ranges are typical adult ranges added for testing; NHANES glucose is not fasting.", font=small, fill="black")
    d.rectangle([40, H - 90, W - 40, H - 40], outline=(180, 0, 0), width=2)
    d.text((70, H - 78), "TEST DATA - REAL ANONYMOUS NHANES VALUES - NOT A CLINICAL LAB DOCUMENT", font=font(True, 19), fill=(180, 0, 0))
    im.save(path)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--count", type=int, default=5)
    ap.add_argument("--diabetic", action="store_true", help="only HbA1c >= 6.5 %%")
    ap.add_argument("--kidney", action="store_true", help="only raised creatinine")
    ap.add_argument("--anemic", action="store_true", help="only low hemoglobin")
    ap.add_argument("--seed", type=int, default=None, help="repeatable random picks")
    args = ap.parse_args()

    df = download()
    df = df[df.RIDAGEYR >= 18]
    if args.diabetic:
        df = df[df.LBXGH >= 6.5]
    if args.kidney:
        df = df[((df.RIAGENDR == 1) & (df.LBXSCR > 1.3)) | ((df.RIAGENDR == 2) & (df.LBXSCR > 1.1))]
    if args.anemic:
        df = df[((df.RIAGENDR == 1) & (df.LBXHGB < 13.5)) | ((df.RIAGENDR == 2) & (df.LBXHGB < 12.0))]
    if df.empty:
        raise SystemExit("No participants match those filters.")

    picks = df.sample(n=min(args.count, len(df)), random_state=args.seed if args.seed is not None else random.randint(0, 10**6))
    os.makedirs(OUT, exist_ok=True)
    summary = []
    for row in picks.itertuples():
        seqn, age = int(row.SEQN), int(row.RIDAGEYR)
        sex = "Male" if int(row.RIAGENDR) == 1 else "Female"
        tests = tests_for(row)
        path = os.path.join(OUT, f"nhanes_{seqn}_{sex.lower()}_{age}.png")
        render(path, seqn, age, sex, tests)
        flags = ", ".join(f"{t[0]} {t[4].lower()}" for t in tests if t[4]) or "all within range"
        summary.append({"file": os.path.basename(path), "seqn": seqn, "age": age, "sex": sex, "abnormal": flags})
        print(f"  {os.path.basename(path)}  ({flags})")
    pd.DataFrame(summary).to_csv(os.path.join(OUT, "patients.csv"), index=False)
    print(f"\nDone: {len(summary)} report(s) in {OUT}")


if __name__ == "__main__":
    main()
