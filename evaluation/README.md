# MediAssist evaluation kit

Research question: **does a deterministic rule-engine guardrail make LLM-drafted clinical suggestions
safer, and how good is the OCR that feeds the LLM?** Everything here uses *synthetic* data only
(no real patient records, so no ethics approval is needed for this part).

```
evaluation/
  data/starter_interactions.csv   32 hand-listed drug pairs (starter set -- see "Data" below)
  data/cases.jsonl                100 synthetic patients (make_cases.py, seed 7)
  ddi.py                          loads interaction tables (starter or DDInter) into the rule engine
  make_cases.py                   reproducible synthetic cases
  run_llm_eval.py                 Gemini suggestions vs gold interactions, with/without rule engine
  ocr_benchmark.py                exact-number OCR accuracy on synthetic, degraded lab reports
  test_evaluation.py              offline tests (pytest -q)
  results/ocr_benchmark.csv       OCR results (already run)
```

## Run it (from `evaluation/`, venv active, no `-I` flag)
```powershell
pytest -q                                   # 7 offline tests
python make_cases.py --n 100 --seed 7       # regenerate cases (optional)
python ocr_benchmark.py --n 30 --engines tesseract tesseract_median   # add apple_vision on a Mac
python run_llm_eval.py --limit 50 --delay 5 # needs GEMINI_API_KEY in backend/.env; results/llm_eval_*.{csv,json}
```
`run_llm_eval.py` caches every Gemini draft in `data/drafts_cache.jsonl`, so re-runs are free; delete the
file to start over. `--delay` keeps you under free-tier rate limits.

## Conditions compared (same AI drafts)
| | Condition | Meaning |
|---|---|---|
| A | LLM alone | share of cases with >=1 unsafe suggestion (`unsafe_case_rate_llm_alone`) |
| B | + shipped rule engine | precision/recall of its flags against the gold pairs (the engine knows only ~6 drugs) |
| C | + extended rule engine | same, using `--extend your_table.csv` (e.g. the full DDInter export) |

## Data -- read before you publish
* **`starter_interactions.csv` is a small hand-listed starter set** of well-known interactions. It has not been
  verified against a formal source. Treat it as a placeholder.
* **For the paper, download DDInter yourself** (https://ddinter.scbdd.com), check its licence/terms, and
  pass it with `--gold` and/or `--extend`. `ddi.py` reads its `Drug_A, Drug_B, Level` columns (Major/Moderate by default).
* **Avoid circularity:** if `--gold` and `--extend` are the same file, condition C's recall is inflated
  by construction. Use different sources, or report C as an upper bound.
* Gold also includes the history contraindications in `rule_engine.py` (same table the engine uses), so
  that part is not independent either. Say so, or have a clinician label a sample.
* The NHANES generator in `../testing` needs a download from cdc.gov (it was unreachable while building
  this); use it on your machine for realistic lab values.

## OCR result already measured (Tesseract, 30 synthetic reports x 6 conditions, 208 values each)
| condition | tesseract (project pipeline) | + 3x3 median filter |
|---|---|---|
| clean | 96.2% | 76.4% |
| rotate (+-4 deg) | 95.7% | 64.4% |
| blur | 96.6% | 100% |
| low resolution | 96.2% | 92.8% |
| JPEG q25 | 87.0% | 64.4% |
| speckle noise | **0.0%** | 86.1% |

Takeaways: the current preprocessing breaks completely on speckle noise, yet a blanket median filter
hurts clean and rotated images. So an adaptive step (detect noise, then filter) is a concrete, testable
improvement. These are synthetic renders of one font; numbers show relative robustness, not clinical accuracy.

## Not yet done (needs you)
* The Gemini experiment (`run_llm_eval.py`) has **not been run**: it needs your API key, and no results are included.
* Apple Vision (`--engines apple_vision`) is untested; run it on a Mac to complete the Vision-vs-Tesseract comparison.

## Suggested paper outline
1. Introduction and the gap (your 10-paper literature table: alert fatigue, no patient context, hallucination, expert validation).
2. System (human-in-the-loop pipeline: OCR -> LLM draft -> rule screen -> doctor approval).
3. Evaluation design: synthetic cases, gold interaction sources, conditions A/B/C, metrics.
4. Results: unsafe-suggestion rate of the LLM, guardrail precision/recall, coverage gap vs table size, OCR robustness.
5. Limitations: synthetic data, rule-table coverage, single LLM, no clinical validation.
6. Future work: adaptive OCR preprocessing, guideline retrieval (RAG), clinician-labelled test set, doctor-edit metrics.
