#!/usr/bin/env python3
"""End-to-end demo: clean sources publish -> inject 3 defect classes
-> the join contract BLOCKS the fanned-out model -> clean the sources
-> KPIs restored exactly and the model publishes again."""
import sys

from gtm_join_kit.cli import _print_table
from gtm_join_kit.detect import check_contract, clean_sources, find_defects
from gtm_join_kit.generator import generate_clean, generate_dirty
from gtm_join_kit.metrics import build_joined_rows, compute_kpis, impact_table


def main() -> int:
    clean = generate_clean()
    truth = compute_kpis(build_joined_rows(clean))
    print(f"Clean sources: {len(clean.crm)} CRM accounts, "
          f"{len(clean.usage)} usage rows, {len(clean.billing)} billing rows")
    print(f"Clean KPIs: {truth}")
    verdict = check_contract(clean)
    assert verdict["publishable"], f"clean control must publish: {verdict}"
    print(f"Join contract on clean sources: PUBLISHABLE {verdict}")

    dirty, planted = generate_dirty()
    print(f"\nDirty sources: {len(dirty.usage)} usage rows "
          f"({len(planted)} planted defects)")
    findings = find_defects(dirty)
    counts: dict[str, int] = {}
    for f in findings:
        counts[f["defect_class"]] = counts.get(f["defect_class"], 0) + 1
    print(f"Findings by class: {counts}")
    assert len(findings) == len(planted), "detector must recover every planted defect"
    print(f"Dirty KPIs: {compute_kpis(build_joined_rows(dirty))}")

    verdict = check_contract(dirty)
    assert not verdict["publishable"], "fan-out must BLOCK publication"
    print(f"Join contract on dirty sources: BLOCKED {verdict['blocked_reasons']}")

    restored_data = clean_sources(dirty)
    restored = compute_kpis(build_joined_rows(restored_data))
    assert restored == truth, f"cleaning must restore KPIs: {restored} != {truth}"
    assert check_contract(restored_data)["publishable"]
    print(f"\nCleaned KPIs restore the truth exactly: {restored}")
    print("Join contract on cleaned sources: PUBLISHABLE")

    print("\nKPI impact table (each class injected alone, then combined):")
    _print_table(impact_table())
    print("\nDemo OK: fan-out blocked publication, cleaning restored every KPI.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
