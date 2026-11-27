"""
diet_planner.py
---------------
Builds a detailed, dietitian-style DRAFT diet plan from what we know about the patient:
medical history, current medicines, symptoms and the values in their lab reports.

The plan lists specific foods to AVOID, LIMIT and EAT MORE OF (each with a reason), a
sample day of meals, and practical notes (including food-medicine interactions).
Foods are ones commonly eaten in India; non-vegetarian options are marked.

Like the rest of the AI draft, this is general guidance for a doctor to review and edit --
not a personalised prescription.
"""

import re

# ---------------------------------------------------------------------------
# 1. Reading lab values out of OCR text
# ---------------------------------------------------------------------------
_LAB_PATTERNS = {
    "hba1c": re.compile(r"(?:hba1c|hb\s*a1c|glycated\s+ha?emoglobin|glycosylated\s+ha?emoglobin)\D{0,20}?(\d{1,2}(?:\.\d{1,2})?)"),
    "glucose": re.compile(r"((?:fasting|fbs|random|rbs|pp|post[- ]?prandial)?[^\n\d]{0,25}?glucose[^\n\d]{0,30}?)(\d{2,3}(?:\.\d)?)"),
    "creatinine": re.compile(r"creatinine\D{0,20}?(\d(?:\.\d{1,2})?)"),
    "hemoglobin": re.compile(r"(?<!glyco)(?<!glycated )(?<!glycosylated )(?:ha?emoglobin|\bhb\b)(?!\s*a1c)\D{0,15}?(\d{1,2}(?:\.\d{1,2})?)"),
    "total_cholesterol": re.compile(r"(?:total\s+)?(?<!hdl )(?<!ldl )(?<!vldl )cholesterol(?:,?\s*total)?\D{0,15}?(\d{2,3})"),
    "ldl": re.compile(r"\bldl\b[^\n\d]{0,25}?(\d{2,3})"),
    "triglycerides": re.compile(r"triglycerides?\D{0,15}?(\d{2,4})"),
    "potassium": re.compile(r"potassium\D{0,15}?(\d(?:\.\d{1,2})?)"),
    "uric_acid": re.compile(r"uric\s+acid\D{0,15}?(\d{1,2}(?:\.\d{1,2})?)"),
}
_FASTING_RE = re.compile(r"fasting|fbs")


def read_lab_values(lab_text: str) -> dict:
    """{test: {"latest": float, "first": float, "fasting": bool}} -- reports are oldest first,
    so the last match is the most recent value."""
    text = (lab_text or "").lower()
    found = {}
    for test, pattern in _LAB_PATTERNS.items():
        matches = list(pattern.finditer(text))
        values = []
        for m in matches:
            try:
                values.append((float(m.group(m.lastindex)), m.group(0)))
            except ValueError:
                continue
        if not values:
            continue
        found[test] = {
            "latest": values[-1][0],
            "first": values[0][0],
            "count": len(values),
            "fasting": bool(_FASTING_RE.search(values[-1][1])),
        }
    return found


# ---------------------------------------------------------------------------
# 2. Working out which diet rules apply
# ---------------------------------------------------------------------------
_HISTORY = {
    "diabetes": re.compile(r"diabet|\bdm\b|blood sugar|high sugar|prediabet"),
    "hypertension": re.compile(r"hypertens|high blood pressure|\bhtn\b|\bbp\b(?!\s*(?:is\s+)?(?:normal|ok|fine|controlled normal))"),
    "cholesterol": re.compile(r"cholesterol|lipid|dyslipid|triglycer"),
    "kidney": re.compile(r"kidney|renal|\bckd\b|nephro"),
    "anemia": re.compile(r"ana?emi"),
    "thyroid": re.compile(r"hypothyroid|thyroid"),
    "acidity": re.compile(r"gastritis|acidity|ulcer|gerd|reflux|heartburn"),
    "liver": re.compile(r"liver|hepat|cirrhosis"),
    "pregnancy": re.compile(r"pregnan"),
    "gout": re.compile(r"gout|uric acid"),
}
_MEDS = {
    "diabetes_med": re.compile(r"metformin|glycomet|glimepiride|gliclazide|insulin|sitagliptin|janumet|vildagliptin|dapagliflozin|empagliflozin"),
    "statin": re.compile(r"atorvastatin|rosuvastatin|simvastatin|lipitor|rosuvas|atorva"),
    "bp_med": re.compile(r"amlodipine|telmisartan|losartan|olmesartan|enalapril|ramipril|lisinopril|metoprolol|atenolol"),
    "k_raising_med": re.compile(r"telmisartan|losartan|olmesartan|enalapril|ramipril|lisinopril|spironolactone"),
    "warfarin": re.compile(r"warfarin|acenocoumarol|acitrom"),
    "thyroxine": re.compile(r"levothyroxine|thyroxine|thyronorm|eltroxin|thyrox"),
    "metformin": re.compile(r"metformin|glycomet|janumet"),
}
_SYMPTOMS = {
    "fever": re.compile(r"fever|temperature|chills"),
    "cold": re.compile(r"cough|cold|runny nose|running nose|sore throat|throat"),
    "gi_upset": re.compile(r"diarrh|loose motion|vomit|nausea|stomach upset|food poisoning"),
    "acidity": re.compile(r"acidity|heartburn|burning in (?:the )?(?:chest|stomach)|gastritis|indigestion"),
}


_NEGATION = re.compile(r"\b(?:no|not|never|denies|without|negative for|nil)\b[^.;,\n]{0,20}$")


def _mentions(pattern: re.Pattern, text: str) -> str | None:
    """First matched substring in `text` that isn't negated just before ("no diabetes", "not diabetic")."""
    for m in pattern.finditer(text):
        if not _NEGATION.search(text[max(0, m.start() - 30):m.start()]):
            return m.group(0)
    return None


def _detect(symptoms: str, history: str, meds: str, labs: dict, sex: str | None) -> tuple[set, list]:
    s, h, m = (symptoms or "").lower(), (history or "").lower(), (meds or "").lower()
    male = (sex or "").lower().startswith("m")
    flags, reasons = set(), []

    for key, pat in _HISTORY.items():
        if _mentions(pat, h):
            flags.add(key)
            reasons.append(f"history mentions {key.replace('_', ' ')}")
    for key, pat in _MEDS.items():
        matched = _mentions(pat, m)
        if matched:
            flags.add(key)
            if key in ("diabetes_med", "statin", "bp_med", "warfarin", "thyroxine"):
                reasons.append(f"takes {matched}")
    if "diabetes_med" in flags:
        flags.add("diabetes")
    if "statin" in flags:
        flags.add("cholesterol")
    if "bp_med" in flags:
        flags.add("hypertension")
    for key, pat in _SYMPTOMS.items():
        if _mentions(pat, s):
            flags.add(key)
            reasons.append(f"symptoms suggest {key.replace('_', ' ')}")

    def trend(test, unit):
        v = labs[test]
        if v["count"] > 1 and v["first"] != v["latest"]:
            return f"{v['first']:g} → {v['latest']:g} {unit}"
        return f"{v['latest']:g} {unit}"

    if "hba1c" in labs:
        a1c = labs["hba1c"]["latest"]
        if a1c >= 6.5:
            flags.add("diabetes")
            reasons.append(f"HbA1c {trend('hba1c', '%')} (diabetes range, ≥ 6.5%)")
        elif a1c >= 5.7:
            flags.add("diabetes")
            reasons.append(f"HbA1c {trend('hba1c', '%')} (prediabetes range, 5.7–6.4%)")
    if "glucose" in labs:
        g = labs["glucose"]
        high = g["latest"] >= (100 if g["fasting"] else 140)
        if high:
            flags.add("diabetes")
            reasons.append(f"{'fasting ' if g['fasting'] else ''}glucose {trend('glucose', 'mg/dL')} (above normal)")
    if "creatinine" in labs and labs["creatinine"]["latest"] > (1.3 if male else 1.1):
        flags.add("kidney")
        reasons.append(f"creatinine {trend('creatinine', 'mg/dL')} (raised -- kidney function needs review)")
    if "hemoglobin" in labs and labs["hemoglobin"]["latest"] < (13.0 if male else 12.0):
        flags.add("anemia")
        reasons.append(f"hemoglobin {trend('hemoglobin', 'g/dL')} (low)")
    if "total_cholesterol" in labs and labs["total_cholesterol"]["latest"] >= 200:
        flags.add("cholesterol")
        reasons.append(f"total cholesterol {trend('total_cholesterol', 'mg/dL')} (≥ 200)")
    if "ldl" in labs and labs["ldl"]["latest"] >= 130:
        flags.add("cholesterol")
        reasons.append(f"LDL {trend('ldl', 'mg/dL')} (≥ 130)")
    if "triglycerides" in labs and labs["triglycerides"]["latest"] >= 150:
        flags.update({"cholesterol", "triglycerides"})
        reasons.append(f"triglycerides {trend('triglycerides', 'mg/dL')} (≥ 150)")
    if "potassium" in labs:
        k = labs["potassium"]["latest"]
        if k > 5.0:
            flags.add("high_potassium")
            reasons.append(f"potassium {trend('potassium', 'mmol/L')} (high)")
        elif k < 3.5:
            flags.add("low_potassium")
            reasons.append(f"potassium {trend('potassium', 'mmol/L')} (low)")
    if "uric_acid" in labs and labs["uric_acid"]["latest"] > (7.0 if male else 6.0):
        flags.add("gout")
        reasons.append(f"uric acid {trend('uric_acid', 'mg/dL')} (high)")

    return flags, list(dict.fromkeys(reasons))


# ---------------------------------------------------------------------------
# 3. Food rules: (food, reason, tags). Tag "high_k" = potassium-rich, dropped when
#    potassium must be restricted.
# ---------------------------------------------------------------------------
RULES = {
    "diabetes": {
        "avoid": [
            ("Sugar, jaggery (gur) and honey in tea, coffee or milk", "they raise blood sugar quickly", {"c:sugar"}),
            ("Sweets and desserts: gulab jamun, jalebi, halwa, barfi, ladoo, kheer, ice cream", "very high in sugar and fat"),
            ("Soft drinks, packaged fruit juices, sweetened lassi, energy drinks", "liquid sugar is absorbed fastest", {"c:sugary_drinks"}),
            ("Maida (refined flour) foods: white bread, naan, bakery biscuits, rusk, cakes, pastries, puffs", "digest fast and spike blood sugar"),
            ("Deep-fried snacks: samosa, kachori, pakora, puri, bhature, chips", "refined carbs plus fat worsen sugar control and weight", {"c:fried"}),
        ],
        "limit": [
            ("White rice, poha and upma made from refined rava", "keep to a small portion (about 1 cup cooked) with dal and vegetables"),
            ("Potato, sweet potato, arbi, corn", "starchy -- count them as part of your grains, not as a vegetable"),
            ("Very sweet fruits: ripe mango, chikoo, grapes, custard apple, banana", "1 small portion a day at most, not with meals; never as juice", {"high_k"}),
            ("Dried fruits like raisins and dates", "concentrated sugar -- 2–3 pieces at most"),
        ],
        "prefer": [
            ("Whole grains: multigrain or whole-wheat roti, brown rice, millets (ragi, jowar, bajra), oats", "release sugar slowly"),
            ("Dal, chana, rajma, moong sprouts, besan chilla", "protein and fibre keep sugar steady"),
            ("Non-starchy vegetables: leafy greens, bitter gourd (karela), bottle gourd (lauki), beans, cauliflower, cabbage, cucumber", "fill half the plate with these", {"c:generic_veg"}),
            ("Lower-sugar fruits: guava, apple, pear, papaya, orange, jamun (1 portion at a time)", "fibre-rich and lower in sugar", {"high_k"}),
            ("Unsweetened curd and buttermilk (chaas), paneer in moderation", "protein without added sugar"),
            ("A small handful (about 10) of unsalted nuts: almonds, walnuts", "healthy fats; helps fullness"),
        ],
        "tips": [
            "Use the plate method: ½ vegetables, ¼ protein (dal/paneer/egg/fish), ¼ whole grains.",
            "Eat at regular times; don't skip meals, especially on diabetes medicine.",
            "A 10–15 minute walk after main meals helps lower blood sugar.",
        ],
    },
    "cholesterol": {
        "avoid": [
            ("Vanaspati, dalda and margarine; bakery items made with them", "trans fats raise bad (LDL) cholesterol"),
            ("Deep-fried foods and anything fried in reused oil", "high in unhealthy fats", {"c:fried"}),
            ("Processed and red meats: sausages, salami, mutton, organ meat", "high in saturated fat and cholesterol"),
            ("Cream, malai, full-fat cheese, butter-rich gravies", "saturated fat"),
        ],
        "limit": [
            ("Ghee, butter and coconut oil", "about 1 teaspoon a day in total"),
            ("Egg yolks", "up to about 1 a day if eaten; egg whites are fine"),
        ],
        "prefer": [
            ("Oats, barley, isabgol (psyllium) and flaxseed (alsi)", "soluble fibre lowers LDL cholesterol"),
            ("Mustard, groundnut or rice-bran oil in small amounts (3–4 teaspoons a day in total)", "better fats than ghee or vanaspati"),
            ("Fish 2× a week (non-veg); otherwise walnuts and flaxseed", "omega-3 fats"),
            ("Plenty of vegetables, dals and whole fruits", "fibre and antioxidants", {"c:generic_veg"}),
        ],
        "tips": ["Prefer roasting, steaming, grilling or tadka with little oil instead of deep-frying."],
    },
    "triglycerides": {
        "avoid": [("Alcohol", "raises triglycerides sharply", {"c:alcohol"})],
        "limit": [("Sugar, sweets and refined carbohydrates", "the liver turns extra sugar into triglycerides", {"c:sugar"})],
    },
    "hypertension": {
        "avoid": [
            ("Pickles (achaar), papad, chutney powders", "very high in salt", {"c:pickles"}),
            ("Packaged salty snacks: chips, namkeen, bhujia, salted nuts", "hidden salt"),
            ("Instant noodles, ready soups, sauces, ketchup, processed cheese", "high in sodium"),
            ("Extra salt at the table, chaat masala and black salt sprinkled on food", "adds a lot of sodium"),
        ],
        "limit": [
            ("Total salt", "under 1 level teaspoon (5 g) a day for all cooking and eating", {"c:salt"}),
            ("Tea/coffee", "2 cups a day"),
            ("Alcohol", "best avoided", {"c:alcohol"}),
        ],
        "prefer": [
            ("Fresh vegetables and fruit at every meal", "potassium and fibre help lower blood pressure", {"high_k", "c:generic_veg"}),
            ("Low-fat curd, buttermilk without salt", "calcium without salt"),
            ("Flavour with lemon, herbs, garlic, ginger, jeera instead of salt", "taste without sodium"),
        ],
    },
    "kidney": {
        "avoid": [
            ("Pickles, papad, packaged and processed foods, salty snacks", "salt makes the kidneys work harder and raises blood pressure", {"c:pickles"}),
            ("Cola drinks and processed cheese", "high in phosphorus"),
            ("Protein powders and supplements, very large meat portions", "extra protein adds load on the kidneys"),
            ("Salt substitutes (e.g. 'low sodium' salts)", "they are usually potassium chloride"),
            ("Herbal/ayurvedic remedies not approved by your doctor", "some can harm the kidneys", {"c:herbal"}),
        ],
        "limit": [
            ("Total salt", "under 1 level teaspoon (5 g) a day", {"c:salt"}),
            ("Protein foods (dal, paneer, egg, chicken)", "normal portions -- don't overdo; the doctor will set a target"),
            ("Fluids", "drink to thirst unless the doctor gives a fluid limit"),
        ],
        "prefer": [
            ("Lower-potassium vegetables: cabbage, cauliflower, bottle gourd (lauki), ridge gourd, capsicum, cucumber", "kidney-friendly choices"),
            ("Lower-potassium fruits: apple, pear, papaya, guava (1 portion a day)", "kidney-friendly choices"),
            ("Fresh home-cooked meals", "you control the salt"),
        ],
        "tips": ["Avoid painkillers like ibuprofen or diclofenac without the doctor's advice -- they can harm the kidneys."],
    },
    "high_potassium": {
        "avoid": [
            ("Coconut water, banana, orange and mosambi juice", "very high in potassium"),
            ("Potato, sweet potato, tomato (especially as purée/soup), spinach in large amounts", "high in potassium"),
            ("Dried fruits (raisins, dates, figs, apricots)", "concentrated potassium"),
        ],
        "tips": [
            "Leaching lowers potassium in vegetables: peel, cut small, soak in warm water 1–2 hours, then boil in plenty of water and throw that water away.",
        ],
    },
    "low_potassium": {
        "prefer": [("Banana, coconut water, orange, potato, tomato, dal", "good sources of potassium", {"high_k"})],
    },
    "anemia": {
        "avoid": [
            ("Tea or coffee with meals or within 1 hour of eating", "tannins block iron absorption"),
            ("Calcium tablets or a large glass of milk together with iron-rich meals or iron tablets", "calcium reduces iron absorption -- keep them 2 hours apart"),
        ],
        "prefer": [
            ("Green leafy vegetables: palak (spinach), methi, amaranth (chaulai), drumstick (moringa) leaves", "plant iron and folate", {"high_k"}),
            ("Dals, chana, rajma, soybean, sprouts, til (sesame), ragi", "iron-rich vegetarian foods"),
            ("Eggs, chicken, fish; liver once a week (non-veg; avoid liver in pregnancy)", "iron that the body absorbs best"),
            ("Vitamin C with iron-rich meals: lemon squeezed on dal or sabzi, amla, guava, orange", "helps absorb plant iron", {"high_k"}),
        ],
        "tips": ["Cooking in an iron kadhai adds a little iron to food."],
    },
    "thyroid": {"tips": []},
    "acidity": {
        "avoid": [
            ("Spicy, chilli-heavy and very oily food; fried snacks", "trigger acid and burning"),
            ("Coffee, strong tea, alcohol, carbonated drinks", "irritate the stomach lining"),
            ("Late, heavy dinners and lying down soon after eating", "push acid upwards"),
        ],
        "limit": [("Citrus fruits, tomato, raw onion on an empty stomach", "can worsen burning in some people")],
        "prefer": [
            ("Small, frequent meals: khichdi, curd rice, idli, oats, boiled vegetables", "gentle on the stomach"),
            ("Cold milk or curd/buttermilk in small amounts, banana, papaya", "soothe acidity in many people", {"high_k"}),
        ],
        "tips": ["Finish dinner at least 2–3 hours before bed."],
    },
    "liver": {
        "avoid": [
            ("Alcohol in any amount", "directly damages the liver", {"c:alcohol"}),
            ("Fried, fatty and fast foods", "add fat to the liver", {"c:fried"}),
            ("Soft drinks, packaged juices and sweets", "sugar (fructose) is turned into fat in the liver", {"c:sugary_drinks"}),
            ("Herbal remedies and supplements not approved by your doctor", "some are toxic to the liver", {"c:herbal"}),
        ],
        "prefer": [("Vegetables, fruit, whole grains, dal; plain coffee in moderation is fine", "support a healthy liver", {"c:generic_veg"})],
    },
    "pregnancy": {
        "avoid": [
            ("Alcohol", "unsafe for the baby at any stage", {"c:alcohol"}),
            ("Raw or undercooked meat, eggs or fish; unpasteurised milk or paneer from unknown sources", "risk of infections like listeria"),
            ("High-mercury fish: shark, swordfish, king mackerel", "mercury affects the baby's development"),
            ("Unripe or semi-ripe papaya", "traditionally avoided in pregnancy"),
        ],
        "limit": [("Caffeine", "under 200 mg a day (about 2 cups of tea or 1 cup of coffee)")],
        "prefer": [("Dal, milk/curd, green vegetables, fruit, eggs or fish (well cooked)", "protein, iron, calcium and folate for mother and baby")],
    },
    "gout": {
        "avoid": [
            ("Alcohol, especially beer", "raises uric acid", {"c:alcohol"}),
            ("Organ meats, red meat, shellfish, sardines", "high in purines"),
            ("Sugary soft drinks and fruit juices", "fructose raises uric acid", {"c:sugary_drinks"}),
        ],
        "prefer": [("Plenty of water, low-fat dairy, vegetables, cherries", "help lower uric acid")],
    },
    "fever": {
        "avoid": [
            ("Oily, spicy and heavy food; street food and outside food", "harder to digest during illness and may carry infection"),
            ("Cold drinks and iced water", "can irritate the throat"),
        ],
        "prefer": [
            ("Plenty of fluids: water, ORS, dal water, clear vegetable soup, nimbu pani", "fever causes fluid loss"),
            ("Coconut water", "replaces salts lost in sweat", {"high_k"}),
            ("Soft, easy foods: khichdi, moong dal, curd rice, idli, boiled vegetables", "gentle and nourishing"),
        ],
    },
    "cold": {
        "avoid": [("Cold drinks, ice cream, chilled water", "can irritate the throat")],
        "prefer": [
            ("Warm water, ginger-tulsi tea, haldi in warm milk, clear soups", "soothe the throat"),
            ("1 teaspoon of honey for cough (adults; not for children under 1)", "can ease coughing"),
        ],
    },
    "gi_upset": {
        "avoid": [
            ("Milk and milk sweets (curd is fine)", "can worsen loose motions for a few days"),
            ("Oily, spicy, fried food; raw salads; outside food", "irritate the gut"),
            ("Caffeine and alcohol", "worsen dehydration"),
        ],
        "prefer": [
            ("ORS after every loose motion, plus water, dal water, rice kanji", "replace lost fluid and salts"),
            ("Soft bland foods: khichdi, curd rice, idli, banana, boiled potato, toast", "easy to digest", {"high_k"}),
        ],
        "tips": ["See a doctor urgently if there is blood in stool, very little urine, or the person can't keep fluids down."],
    },
}

# Food-medicine interactions (added whenever the medicine is mentioned)
MED_NOTES = {
    "metformin": "Metformin: avoid alcohol (risk of very low sugar and lactic acidosis); take with meals.",
    "statin": "Statin (e.g. atorvastatin): avoid grapefruit and grapefruit juice; limit alcohol.",
    "warfarin": (
        "Warfarin: keep green leafy vegetables (palak, methi, cabbage, broccoli) at a STEADY amount every week -- "
        "don't suddenly increase or stop them, because vitamin K changes how warfarin works. Avoid alcohol and "
        "cranberry juice; ask before taking any herbal supplement."
    ),
    "thyroxine": "Thyroid tablet: take on an empty stomach with water, 30–60 minutes before tea, coffee, milk, soy or calcium/iron tablets.",
    "k_raising_med": "This blood-pressure medicine can raise potassium: don't use salt substitutes; ask before taking potassium-rich drinks like coconut water daily.",
}


# ---------------------------------------------------------------------------
# 4. Putting the plan together
# ---------------------------------------------------------------------------
def _sample_day(flags: set) -> list[tuple[str, str]]:
    sick = flags & {"fever", "gi_upset"}
    no_sugar = "diabetes" in flags
    low_k = "high_potassium" in flags
    fruit = "apple or pear" if low_k else ("guava or apple" if no_sugar else "a seasonal fruit")
    tea = "tea/coffee without sugar" if no_sugar else "tea/coffee with little sugar"
    if "anemia" in flags:
        tea += " -- at least 1 hour away from meals"

    if sick:
        return [
            ("Morning", "Warm water or ORS; 1 glass dal water or clear soup"),
            ("Breakfast", "2 soft idlis or a small bowl of rice kanji / suji porridge (no sugar if diabetic)"),
            ("Mid-morning", "ORS or nimbu pani" + ("" if low_k else "; coconut water")),
            ("Lunch", "Moong dal khichdi with a little ghee, or curd rice"),
            ("Evening", "Clear vegetable soup; toast or 2 marie biscuits"),
            ("Dinner", "Soft khichdi or dal + rice; boiled vegetables"),
        ]
    breakfast = "Vegetable oats or moong dal chilla with mint chutney; or 2 idlis with sambar"
    if "diabetes" in flags:
        breakfast = "Moong dal / besan chilla with vegetables, or vegetable oats upma (no sugar)"
    return [
        ("Early morning", "1 glass warm water" + ("; 5 soaked almonds" if "kidney" not in flags else "")),
        ("Breakfast", breakfast + f"; {tea}"),
        ("Mid-morning", f"1 portion {fruit}" + (" or a small bowl of sprouts" if "anemia" in flags else "")),
        (
            "Lunch",
            "2 whole-wheat/multigrain rotis or 1 cup brown rice + 1 bowl dal + 1 bowl green sabzi + salad"
            + (" + buttermilk without salt" if "hypertension" in flags else " + curd/buttermilk")
            + (" (squeeze lemon on dal for iron)" if "anemia" in flags else ""),
        ),
        ("Evening", ("roasted chana or makhana (unsalted)" if "hypertension" in flags or "kidney" in flags else "roasted chana or makhana") + f"; {tea}"),
        (
            "Dinner (2–3 hours before bed)",
            "1–2 rotis or a small bowl of millet khichdi + sabzi + dal or paneer/egg/fish"
            + (" (grilled/steamed, not fried)" if "cholesterol" in flags else ""),
        ),
    ]


def build_diet_plan(symptoms: str, medical_history: str, current_medications: str, lab_text: str = "",
                    age: int | None = None, sex: str | None = None) -> dict:
    labs = read_lab_values(lab_text)
    flags, reasons = _detect(symptoms, medical_history, current_medications, labs, sex)

    plan = {"based_on": reasons, "avoid": [], "limit": [], "prefer": [], "sample_day": [], "tips": [], "medicine_notes": []}
    seen = set()
    restrict_k = "high_potassium" in flags
    order = ["diabetes", "cholesterol", "triglycerides", "hypertension", "kidney", "high_potassium", "low_potassium",
             "anemia", "acidity", "liver", "pregnancy", "gout", "fever", "cold", "gi_upset", "thyroid"]
    for key in order:
        if key not in flags:
            continue
        rules = RULES.get(key, {})
        for section in ("avoid", "limit", "prefer"):
            for item in rules.get(section, []):
                food, reason = item[0], item[1]
                tags = item[2] if len(item) > 2 else set()
                if "pregnancy" in flags and "liver once a week" in food:
                    food = "Eggs, chicken, fish -- always well cooked (avoid liver in pregnancy: too much vitamin A)"
                if restrict_k and section == "prefer" and "high_k" in tags:
                    continue  # don't recommend potassium-rich foods when potassium is high
                concepts = {t for t in tags if t.startswith("c:")}
                if food in seen or concepts & seen:
                    continue  # same advice already given for another condition
                seen.add(food)
                seen.update(concepts)
                plan[section].append({"food": food, "reason": reason})
        plan["tips"].extend(t for t in rules.get("tips", []) if t not in plan["tips"])

    for key, note in MED_NOTES.items():
        if key in flags:
            plan["medicine_notes"].append(note)

    if not (plan["avoid"] or plan["prefer"]):
        plan["based_on"].append("no specific condition found -- general healthy-eating plan")
        plan["avoid"] = [
            {"food": "Sugary drinks, packaged juices and sweets", "reason": "empty calories"},
            {"food": "Deep-fried and packaged snacks", "reason": "unhealthy fats and salt"},
            {"food": "Too much salt, pickles and papad", "reason": "raise blood pressure over time"},
        ]
        plan["prefer"] = [
            {"food": "Whole grains, dal, vegetables, fruit, curd, nuts", "reason": "balanced nutrition"},
        ]

    if "kidney" not in flags:
        plan["tips"].append("Drink about 8–10 glasses of water a day unless the doctor advises otherwise.")
    plan["tips"].append("This is a general draft -- the doctor (or a dietitian) should adjust portions to the patient's weight, activity and other conditions.")
    plan["sample_day"] = [{"meal": m, "food": f} for m, f in _sample_day(flags)]
    return plan


# ---------------------------------------------------------------------------
# 5. Text form (what the doctor edits and the patient finally sees)
# ---------------------------------------------------------------------------
def format_diet_plan(plan: dict) -> str:
    def items(entries):
        lines = []
        for e in entries or []:
            if isinstance(e, dict):
                food, reason = str(e.get("food", "")).strip(), str(e.get("reason", "")).strip()
                if food:
                    lines.append(f"• {food}" + (f" — {reason}" if reason else ""))
            elif str(e).strip():
                lines.append(f"• {str(e).strip()}")
        return lines

    out = []
    if plan.get("based_on"):
        out.append("BASED ON: " + "; ".join(str(b) for b in plan["based_on"]))
    for title, key in (("FOODS TO AVOID", "avoid"), ("LIMIT", "limit"), ("EAT MORE OF", "prefer")):
        lines = items(plan.get(key))
        if lines:
            out += ["", title, *lines]
    day = plan.get("sample_day") or []
    if day:
        out += ["", "SAMPLE DAY"]
        for d in day:
            if isinstance(d, dict):
                out.append(f"• {str(d.get('meal', '')).strip()}: {str(d.get('food', '')).strip()}")
            else:
                out.append(f"• {d}")
    notes = [str(n).strip() for n in plan.get("medicine_notes") or [] if str(n).strip()]
    if notes:
        out += ["", "FOOD & MEDICINE", *[f"• {n}" for n in notes]]
    tips = [str(t).strip() for t in plan.get("tips") or [] if str(t).strip()]
    if tips:
        out += ["", "GOOD TO KNOW", *[f"• {t}" for t in tips]]
    return "\n".join(out).strip()
