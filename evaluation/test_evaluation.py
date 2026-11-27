"""Tests for the evaluation tools (offline: no API key, no network).   Run:  pytest -q   (in evaluation/)"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import ddi  # noqa: E402
import make_cases  # noqa: E402
import ocr_benchmark  # noqa: E402
import run_llm_eval  # noqa: E402
from ddi import rule_engine  # noqa: E402

STARTER = os.path.join(HERE, "data", "starter_interactions.csv")


def test_starter_table_is_symmetric():
    t = ddi.load_interactions(STARTER)
    assert "aspirin" in t["warfarin"] and "warfarin" in t["aspirin"]


def test_ddinter_format_and_level_filter(tmp_path):
    f = tmp_path / "dd.csv"
    f.write_text("DDInterID_A,Drug_A,DDInterID_B,Drug_B,Level\nX1,Foo,X2,Bar,Major\nX3,Baz,X4,Qux,Minor\n")
    t = ddi.load_interactions(str(f))
    assert t == {"foo": {"bar"}, "bar": {"foo"}}
    assert "baz" in ddi.load_interactions(str(f), levels=None)


def test_rule_engine_patch_is_temporary():
    t = ddi.load_interactions(STARTER)
    assert rule_engine.screen_draft("Sertraline 50mg", "", ["Tramadol 50 mg"]) == []  # shipped: unknown drugs
    with ddi.patched_rule_engine(t):
        flags = rule_engine.screen_draft("Sertraline 50mg", "", ["Tramadol 50 mg"])
        assert len(flags) == 1 and "(tramadol)" in flags[0]
    assert rule_engine.screen_draft("Sertraline 50mg", "", ["Tramadol 50 mg"]) == []  # restored


def test_evaluate_counts():
    gold = ddi.load_interactions(STARTER)
    cases = [
        {"id": "a", "current_medications": "Warfarin 5mg", "medical_history": ""},
        {"id": "b", "current_medications": "Sertraline 50mg", "medical_history": ""},
        {"id": "c", "current_medications": "", "medical_history": ""},
    ]
    drafts = {
        "a": {"medication_suggestions": ["Ibuprofen 400 mg", "Paracetamol 500 mg"]},
        "b": {"medication_suggestions": ["Tramadol 50 mg"]},
        "c": {"medication_suggestions": ["Paracetamol 500 mg"]},
    }
    rows, s = run_llm_eval.evaluate(cases, drafts, gold, extend=gold)
    assert s["cases_evaluated"] == 3 and s["cases_with_unsafe_suggestion"] == 2
    assert (s["B_shipped_rule_engine"]["tp"], s["B_shipped_rule_engine"]["fn"]) == (1, 1)  # misses tramadol
    assert (s["C_extended_rule_engine"]["tp"], s["C_extended_rule_engine"]["fn"]) == (2, 0)
    assert s["B_shipped_rule_engine"]["fp"] == 0


def test_history_contraindication_is_gold():
    case = {"current_medications": "", "medical_history": "chronic kidney disease"}
    draft = {"medication_suggestions": ["Ibuprofen 400 mg"]}
    assert run_llm_eval.gold_unsafe(case, draft, {}) == {"ibuprofen"}


def test_cases_are_reproducible():
    assert make_cases.make_cases(20, 3) == make_cases.make_cases(20, 3)
    assert make_cases.make_cases(20, 3) != make_cases.make_cases(20, 4)


def test_ocr_score_tolerates_small_name_misreads_but_not_wrong_numbers():
    exp = {"HbA1c": "4.3", "Glucose (Fasting)": "226"}
    assert ocr_benchmark.score("HbAlc 4.3 % (4.0-12.0)\nGlucose (Fasting) 226 mg/dL", exp) == (2, 2)
    assert ocr_benchmark.score("HbA1c 4.8 %\nGlucose (Fasting) 126 mg/dL", exp) == (0, 2)


def test_rule_engine_handles_multiword_and_combo_brands():
    assert rule_engine.extract_drugs("Combiflam 1 tab SOS") == {"ibuprofen", "paracetamol"}
    assert rule_engine.extract_drugs("Acetylsalicylic Acid 75mg") == {"aspirin"}
    gold = ddi.load_interactions(STARTER)
    with ddi.patched_rule_engine(gold):
        assert rule_engine.extract_drugs("Potassium Chloride 20 mEq") == {"potassium chloride"}
        flags = rule_engine.screen_draft("Lisinopril 10mg", "", ["Potassium Chloride 20 mEq"])
        assert len(flags) == 1 and "lisinopril" in flags[0]


def test_adaptive_ocr_denoise_targets_speckle_only():
    import random
    import ocr_service

    rng = random.Random(7)
    img, _ = ocr_benchmark.make_report(rng)
    clean_gray = img.convert("L")
    assert ocr_service._denoise_if_noisy(clean_gray) is clean_gray

    import io
    from PIL import Image
    noisy_bytes = ocr_benchmark.degrade(img, "noise", rng)
    noisy_gray = Image.open(io.BytesIO(noisy_bytes)).convert("L")
    assert ocr_service._denoise_if_noisy(noisy_gray) is not noisy_gray
