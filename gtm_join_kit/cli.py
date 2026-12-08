"""CLI: KPI impact table, findings, clean metrics, contract check."""
from __future__ import annotations

import argparse
import json
import sys

from .detect import check_contract, find_defects
from .generator import generate_clean, generate_dirty
from .metrics import build_joined_rows, compute_kpis, impact_table


def _print_table(rows) -> None:
    print(f"{'defect class':<20} {'kpi':<18} {'WITH':>10} {'CLEANED':>10} "
          f"{'distort':>10} {'distort %':>10}")
    for r in rows:
        print(f"{r['defect_class']:<20} {r['kpi']:<18} "
              f"{r['value_with_defects']:>10} {r['value_cleaned']:>10} "
              f"{r['distortion']:>10} {r['distortion_pct']:>10.2f}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="gtm-join-kit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("table", help="KPI impact table (defects vs cleaned)")
    t.add_argument("--seed", type=int, default=42)
    t.add_argument("--accounts", type=int, default=120)
    t.add_argument("--format", choices=["text", "json"], default="text")
    f = sub.add_parser("findings", help="finding counts on the combined dirty sources")
    f.add_argument("--seed", type=int, default=42)
    f.add_argument("--accounts", type=int, default=120)
    m = sub.add_parser("metrics", help="clean-source headline KPIs")
    m.add_argument("--seed", type=int, default=42)
    m.add_argument("--accounts", type=int, default=120)
    c = sub.add_parser("check", help="join-contract publish gate "
                                     "(exit 1 when publication is blocked)")
    c.add_argument("--seed", type=int, default=42)
    c.add_argument("--accounts", type=int, default=120)
    c.add_argument("--dirty", action="store_true",
                   help="check the combined dirty sources instead of the clean ones")
    args = ap.parse_args(argv)

    if args.cmd == "table":
        rows = impact_table(args.seed, args.accounts)
        if args.format == "json":
            print(json.dumps(rows, indent=2, sort_keys=True))
        else:
            _print_table(rows)
        return 0
    if args.cmd == "findings":
        dirty, _ = generate_dirty(args.seed, args.accounts)
        counts: dict[str, int] = {}
        for finding in find_defects(dirty):
            counts[finding["defect_class"]] = counts.get(finding["defect_class"], 0) + 1
        print(json.dumps(counts, indent=2, sort_keys=True))
        return 0
    if args.cmd == "metrics":
        clean = generate_clean(args.seed, args.accounts)
        print(json.dumps(compute_kpis(build_joined_rows(clean)),
                         indent=2, sort_keys=True))
        return 0
    if args.cmd == "check":
        data = generate_dirty(args.seed, args.accounts)[0] if args.dirty \
            else generate_clean(args.seed, args.accounts)
        verdict = check_contract(data)
        print(json.dumps(verdict, indent=2, sort_keys=True))
        return 0 if verdict["publishable"] else 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
