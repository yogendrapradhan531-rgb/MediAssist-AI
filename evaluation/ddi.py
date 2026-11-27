"""
ddi.py -- loads drug-interaction tables and lets the project's rule engine be run with them.

Accepted CSV layouts (column names are case-insensitive):
  * starter file:  drug_a, drug_b, severity, note
  * DDInter export: Drug_A, Drug_B, Level          (download it yourself from ddinter.scbdd.com
                                                    and check its licence before publishing)
"""

import contextlib
import csv
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend")))
import rule_engine  # noqa: E402

DEFAULT_LEVELS = {"major", "moderate"}


def load_interactions(paths, levels=DEFAULT_LEVELS) -> dict[str, set[str]]:
    """Symmetric map: drug -> set of drugs it interacts with (only the given severity levels)."""
    table: dict[str, set[str]] = {}
    for path in ([paths] if isinstance(paths, str) else paths):
        with open(path, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                row = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
                a, b = row.get("drug_a", "").lower(), row.get("drug_b", "").lower()
                level = (row.get("severity") or row.get("level") or "major").lower()
                if a and b and a != b and (levels is None or level in levels):
                    table.setdefault(a, set()).add(b)
                    table.setdefault(b, set()).add(a)
    return table


@contextlib.contextmanager
def patched_rule_engine(interactions: dict[str, set[str]]):
    """Temporarily teach the rule engine extra drugs and interactions (restored on exit)."""
    saved = (rule_engine.DRUG_ALIASES, rule_engine.INTERACTIONS, rule_engine._INDEX)
    aliases = {k: set(v) for k, v in rule_engine.DRUG_ALIASES.items()}
    merged = {k: set(v) for k, v in rule_engine.INTERACTIONS.items()}
    for drug, partners in interactions.items():
        if drug != "alcohol":
            aliases.setdefault(drug, {drug})
        merged.setdefault(drug, set()).update(partners)
        for p in partners:
            if p != "alcohol":
                aliases.setdefault(p, {p})
    rule_engine.DRUG_ALIASES, rule_engine.INTERACTIONS = aliases, merged
    rule_engine.rebuild_index()
    try:
        yield
    finally:
        rule_engine.DRUG_ALIASES, rule_engine.INTERACTIONS, rule_engine._INDEX = saved
