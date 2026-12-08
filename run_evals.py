#!/usr/bin/env python3
"""Golden evals -> eval_report.json (byte-stable: sorted keys, no
timestamps, no randomness beyond the fixed seeds).

E1 determinism          clean sources identical across generations
E2 exact recovery       per class: detector findings == planted record
E3 cleaning restores    per class + combined: cleaned KPIs == clean
E4 distortion direction each class moves its one KPI as designed;
                        headline: fan-out inflates pipeline coverage
E5 combined totals      combined findings == combined planted, by class
E6 scope guard          DEFECT_CLASSES is exactly the three classes
E7 join contract        clean publishes, fan-out blocks, orphan blocks
E8 hand-checked KPIs    a 3-account fixture computed by hand
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from gtm_join_kit.detect import check_contract, clean_sources, find_defects
from gtm_join_kit.generator import INJECTORS, generate_clean, generate_dirty
from gtm_join_kit.metrics import build_joined_rows, compute_kpis, impact_table
from gtm_join_kit.model import (DEFECT_CLASSES, BillingRow, CrmRow,
                                SourceData, UsageRow)


def _counts(items, key="defect_class"):
    out: dict[str, int] = {}
    for it in items:
        out[it[key]] = out.get(it[key], 0) + 1
    return out


def main() -> int:
    evals = []

    def record(eid, name, passed, detail):
        evals.append({"id": eid, "name": name, "passed": bool(passed), "detail": detail})

    clean = generate_clean()
    truth = compute_kpis(build_joined_rows(clean))

    # E1
    record("E1", "determinism", clean == generate_clean(),
           f"clean sources ({len(clean.crm)} accounts) identical across generations")

    # E2 + E3 per class
    e2_ok, e3_ok, e2_detail, e3_detail = True, True, {}, {}
    for cls, injector in INJECTORS.items():
        dirty, planted = injector(clean)
        found = [f for f in find_defects(dirty) if f["defect_class"] == cls]
        e2_detail[cls] = {"planted": len(planted), "found": len(found)}
        e2_ok &= len(found) == len(planted)
        restored = compute_kpis(build_joined_rows(clean_sources(dirty))) == truth
        e3_detail[cls] = {"restored": restored}
        e3_ok &= restored
    record("E2", "exact planted recovery per class", e2_ok, e2_detail)
    record("E3", "cleaning restores clean KPIs per class", e3_ok, e3_detail)

    # E4 directions as designed: mismatch drops active accounts,
    # fan-out inflates pipeline coverage, skew drops the NRR proxy.
    rows = {r["defect_class"]: r for r in impact_table()}
    expected_sign = {"key-mismatch": -1, "grain-fan-out": +1, "currency-skew": -1}
    e4_detail, e4_ok = {}, True
    for cls, sign in expected_sign.items():
        d = rows[cls]["distortion"]
        ok = d != 0 and (d > 0) == (sign > 0)
        e4_detail[cls] = {"kpi": rows[cls]["kpi"], "distortion": d,
                          "distortion_pct": rows[cls]["distortion_pct"],
                          "as_designed": ok}
        e4_ok &= ok
    record("E4", "distortion direction per class (fan-out inflates coverage)",
           e4_ok, e4_detail)

    # E5 combined
    dirty_all, planted_all = generate_dirty()
    found_all = find_defects(dirty_all)
    e5_ok = _counts(found_all) == _counts(planted_all) and \
        compute_kpis(build_joined_rows(clean_sources(dirty_all))) == truth
    record("E5", "combined sources exact recovery + restoration", e5_ok,
           {"planted_by_class": _counts(planted_all),
            "found_by_class": _counts(found_all)})

    # E6
    record("E6", "scope: exactly three defect classes",
           DEFECT_CLASSES == ["key-mismatch", "grain-fan-out", "currency-skew"],
           {"defect_classes": DEFECT_CLASSES})

    # E7 contract: clean publishes; the fan-out dirty sources block;
    # a source set with orphan rows above the threshold also blocks.
    fan_dirty, _ = INJECTORS["grain-fan-out"](clean)
    orphans = SourceData(
        clean.crm,
        clean.usage + tuple(UsageRow(f"ORPH-{i:03d}", 9, 20) for i in range(1, 21)),
        clean.billing)
    e7 = {
        "clean_publishable": check_contract(clean)["publishable"],
        "fanout_blocked": not check_contract(fan_dirty)["publishable"],
        "orphan_blocked": not check_contract(orphans)["publishable"],
        "cleaned_dirty_publishable":
            check_contract(clean_sources(dirty_all))["publishable"],
    }
    record("E7", "join contract gates publication", all(e7.values()), e7)

    # E8 hand fixture: A active + won billing, B inactive, C active.
    fixture = SourceData(
        crm=(CrmRow("A", "Account A", "smb", 100_000, 10_000),
             CrmRow("B", "Account B", "smb", 50_000, 10_000),
             CrmRow("C", "Account C", "smb", 50_000, 10_000)),
        usage=(UsageRow("A", 10, 40), UsageRow("B", 0, 0), UsageRow("C", 7, 21)),
        billing=(BillingRow("A", 11_000, "USD"), BillingRow("B", 10_000, "USD"),
                 BillingRow("C", 9_000, "USD")),
    )
    m = compute_kpis(build_joined_rows(fixture))
    e8_ok = m["pipeline_coverage"] == 0.04 and m["active_accounts"] == 2 \
        and m["nrr_proxy"] == 1.0
    record("E8", "hand-checked KPI fixture", e8_ok, {"kpis": m})

    passed = sum(1 for e in evals if e["passed"])
    report = {
        "kit": "gtm-data-foundation-join-kit",
        "seed": 42,
        "accounts": 120,
        "evals": evals,
        "passed": passed,
        "total": len(evals),
        "impact_table": impact_table(),
        "clean_kpis": truth,
        "clean_contract": check_contract(clean),
    }
    out = Path(__file__).parent / "eval_report.json"
    out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(f"{passed}/{len(evals)} evals passed -> {out}")
    return 0 if passed == len(evals) else 1


if __name__ == "__main__":
    sys.exit(main())
