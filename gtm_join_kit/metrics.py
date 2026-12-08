"""The naive join and the three KPIs it feeds.

Naive join (what a dashboard that trusts the sources computes):
exact-key LEFT JOIN of usage and billing onto CRM -- one joined row
per usage match, one row with zero usage when nothing matches.

KPI formulas, and why each is exposed to exactly one defect class:

* pipeline_coverage = pipeline summed over JOINED ROWS / quota.
  A row-level sum: grain fan-out counts a fanned account's pipeline
  once per usage row, so coverage inflates.
* active_accounts = DISTINCT accounts with active_users >= 5.
  A distinct count: fan-out cannot move it, but a key mismatch
  drops the account's usage row from the join, so it reads low.
* nrr_proxy = billing summed over DISTINCT accounts / baseline ARR
  summed over distinct accounts. Distinct-account sums: fan-out
  cannot move it, but amounts stored in EUR / GBP and summed as USD
  understate billing, so it reads low under currency skew.

Cleaning (detect.clean_sources) normalizes keys, pre-aggregates
usage, and converts currencies before the join, so the same
formulas on the cleaned join return the true readouts.
"""
from __future__ import annotations

from .model import ACTIVE_USER_THRESHOLD, QUOTA_USD, JoinedRow, SourceData


def build_joined_rows(data: SourceData) -> list[JoinedRow]:
    usage_by_key: dict[str, list] = {}
    for u in data.usage:
        usage_by_key.setdefault(u.account_key, []).append(u)
    billing_by_key = {b.account_key: b for b in data.billing}

    rows: list[JoinedRow] = []
    for c in data.crm:
        bill = billing_by_key.get(c.account_id)
        amount = bill.amount if bill else 0
        matches = usage_by_key.get(c.account_id)
        if not matches:
            rows.append(JoinedRow(c.account_id, c.pipeline_usd,
                                  c.baseline_arr_usd, 0, amount))
            continue
        for u in matches:
            rows.append(JoinedRow(c.account_id, c.pipeline_usd,
                                  c.baseline_arr_usd, u.active_users, amount))
    return rows


def compute_kpis(rows: list[JoinedRow]) -> dict:
    pipeline_row_sum = sum(r.pipeline_usd for r in rows)
    active = {r.account_id for r in rows
              if r.active_users >= ACTIVE_USER_THRESHOLD}
    billing_by_acct: dict[str, int] = {}
    baseline_by_acct: dict[str, int] = {}
    for r in rows:
        billing_by_acct.setdefault(r.account_id, r.billing_amount)
        baseline_by_acct.setdefault(r.account_id, r.baseline_arr_usd)
    billing_total = sum(billing_by_acct.values())
    baseline_total = sum(baseline_by_acct.values())
    return {
        "pipeline_coverage": round(pipeline_row_sum / QUOTA_USD, 6),
        "active_accounts": len(active),
        "nrr_proxy": round(billing_total / baseline_total, 6) if baseline_total else 0.0,
        "pipeline_total_usd": pipeline_row_sum,
        "billing_total_usd": billing_total,
        "joined_rows": len(rows),
    }


# The one KPI each defect class is priced in.
PRIMARY_KPI = {
    "key-mismatch": "active_accounts",
    "grain-fan-out": "pipeline_coverage",
    "currency-skew": "nrr_proxy",
}


def impact_row(defect_class: str, dirty: SourceData,
               clean_reference: SourceData) -> dict:
    from .detect import clean_sources

    with_defects = compute_kpis(build_joined_rows(dirty))
    cleaned = compute_kpis(build_joined_rows(clean_sources(dirty)))
    assert cleaned == compute_kpis(build_joined_rows(clean_reference))
    kpi = PRIMARY_KPI[defect_class]
    w, c = with_defects[kpi], cleaned[kpi]
    return {
        "defect_class": defect_class,
        "kpi": kpi,
        "value_with_defects": w,
        "value_cleaned": c,
        "distortion": round(w - c, 6),
        "distortion_pct": round((w - c) / c * 100, 4) if c else 0.0,
    }


def impact_table(seed: int = 42, n_accounts: int = 120) -> list[dict]:
    """One row per defect class (injected alone) plus a combined row
    priced in the headline KPI, pipeline coverage."""
    from .generator import INJECTORS, generate_clean, generate_dirty

    clean = generate_clean(seed, n_accounts)
    rows = [impact_row(cls, injector(clean)[0], clean)
            for cls, injector in INJECTORS.items()]
    dirty_all, _ = generate_dirty(seed, n_accounts)
    combined = impact_row("grain-fan-out", dirty_all, clean)
    combined["defect_class"] = "all-three-combined"
    rows.append(combined)
    return rows
