"""Detection, cleaning, and the join contract for exactly three
defect classes.

* key-mismatch   -- a usage / billing key that is not the canonical
  CRM id but normalizes to one (trim + upper-case). Repair:
  normalize the key.
* grain-fan-out  -- more than one usage row for the same normalized
  account key in an account-grain table. Repair: pre-aggregate
  usage to account grain (dedupe to one row per account) BEFORE
  the join, so the join cannot fan out.
* currency-skew  -- a billing row denominated in a non-USD currency
  whose amount would be summed as if it were USD. Repair: convert
  to USD with the fixed FX table.

The join contract is the publish gate. It refuses to publish the
source-of-truth model when the fan-out rate or the orphan rate
exceeds its threshold. The orphan rate lives ONLY here -- orphan
rows are not a headline defect class in this kit.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import replace

from .model import (FX_TO_USD, MAX_FANOUT_RATE, MAX_ORPHAN_RATE,
                    BillingRow, SourceData, normalize_key)


def find_defects(data: SourceData) -> list[dict]:
    crm_ids = {c.account_id for c in data.crm}
    findings: list[dict] = []

    for source, rows in (("usage", data.usage), ("billing", data.billing)):
        for row in rows:
            if row.account_key not in crm_ids and \
                    normalize_key(row.account_key) in crm_ids:
                findings.append({
                    "defect_class": "key-mismatch",
                    "account_id": normalize_key(row.account_key),
                    "source": source,
                    "detail": f"{source} key {row.account_key!r} != canonical id",
                })

    usage_keys = Counter(normalize_key(u.account_key) for u in data.usage)
    for acct in sorted(usage_keys):
        if acct in crm_ids and usage_keys[acct] > 1:
            findings.append({
                "defect_class": "grain-fan-out",
                "account_id": acct,
                "source": "usage",
                "detail": f"{usage_keys[acct]} usage rows for one account",
            })

    for b in data.billing:
        if b.currency != "USD":
            findings.append({
                "defect_class": "currency-skew",
                "account_id": normalize_key(b.account_key),
                "source": "billing",
                "detail": f"billing amount denominated in {b.currency}",
            })

    findings.sort(key=lambda f: (f["defect_class"], f["account_id"], f["source"]))
    return findings


def clean_sources(data: SourceData) -> SourceData:
    """Normalize keys, pre-aggregate usage to account grain, and
    convert every billing amount to USD. On this kit's synthetic
    sources, cleaning restores the clean KPIs exactly."""
    seen: set[str] = set()
    usage = []
    for u in data.usage:
        key = normalize_key(u.account_key)
        if key in seen:
            continue
        seen.add(key)
        usage.append(replace(u, account_key=key))

    billing = []
    for b in data.billing:
        num, den = FX_TO_USD[b.currency]
        billing.append(BillingRow(normalize_key(b.account_key),
                                  b.amount * num // den, "USD"))
    return SourceData(data.crm, tuple(usage), tuple(billing))


def fanout_rate(data: SourceData) -> float:
    if not data.usage:
        return 0.0
    distinct = len({normalize_key(u.account_key) for u in data.usage})
    return round((len(data.usage) - distinct) / len(data.usage), 6)


def orphan_rate(data: SourceData) -> float:
    crm_ids = {c.account_id for c in data.crm}
    rows = list(data.usage) + list(data.billing)
    if not rows:
        return 0.0
    orphans = sum(1 for r in rows if normalize_key(r.account_key) not in crm_ids)
    return round(orphans / len(rows), 6)


def check_contract(data: SourceData) -> dict:
    """The publish gate: BLOCKS (publishable=False) when the fan-out
    rate or the orphan rate exceeds its threshold. A clean source
    publishes; a fanned-out source does not."""
    fr, orr = fanout_rate(data), orphan_rate(data)
    reasons = []
    if fr > MAX_FANOUT_RATE:
        reasons.append(f"fan-out rate {fr} exceeds threshold {MAX_FANOUT_RATE}")
    if orr > MAX_ORPHAN_RATE:
        reasons.append(f"orphan rate {orr} exceeds threshold {MAX_ORPHAN_RATE}")
    return {
        "publishable": not reasons,
        "fanout_rate": fr,
        "orphan_rate": orr,
        "max_fanout_rate": MAX_FANOUT_RATE,
        "max_orphan_rate": MAX_ORPHAN_RATE,
        "blocked_reasons": reasons,
    }
