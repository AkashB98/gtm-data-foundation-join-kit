"""Deterministic synthetic CRM / usage / billing sources + injectors.

The clean generator builds 120 accounts. CRM carries one row per
account; usage is at account grain (one row per account); billing is
one USD row per account. Amounts are integers chosen divisible so
the FX conversions in this kit are exact.

Each injector adds exactly one defect class and returns a planting
record in the same units the detector reports, so evals can assert
exact recovery:

* key-mismatch   -- 1 finding per re-keyed usage row
* grain-fan-out  -- 1 finding per fanned-out account
* currency-skew  -- 1 finding per non-USD billing row

Target selection is deliberate: fan-out hits the largest-pipeline
accounts (so pipeline coverage inflates hard), key mismatch hits
active accounts (so the active count drops), and currency skew
re-denominates billing into EUR / GBP whose numeric amounts are
smaller than the USD value (so the NRR proxy reads low).
"""
from __future__ import annotations

import random
from dataclasses import replace

from .model import BillingRow, CrmRow, SourceData, UsageRow

BASE_SEED = 42
DEFAULT_ACCOUNTS = 120
SEGMENTS = ["mid-market", "enterprise", "smb"]


def generate_clean(seed: int = BASE_SEED,
                   n_accounts: int = DEFAULT_ACCOUNTS) -> SourceData:
    rng = random.Random(seed)
    crm, usage, billing = [], [], []
    for i in range(1, n_accounts + 1):
        acct = f"ACCT-{i:04d}"
        pipeline = rng.randrange(10_000, 60_001, 1_000)
        baseline = rng.randrange(6_000, 30_001, 600)
        pct = rng.choice([90, 100, 110, 120])
        bill_usd = baseline * pct // 100
        active = rng.randint(0, 50)
        crm.append(CrmRow(acct, f"Account {i:04d}", rng.choice(SEGMENTS),
                          pipeline, baseline))
        usage.append(UsageRow(acct, active, active * rng.randint(2, 9)))
        billing.append(BillingRow(acct, bill_usd, "USD"))
    return SourceData(tuple(crm), tuple(usage), tuple(billing))


# -------------------------------------------------------------- injectors

def inject_key_mismatch(data: SourceData, count: int = 10,
                        exclude=frozenset()):
    """Re-key usage rows of active accounts with variant keys
    (lower-cased, or padded with a trailing space). A naive exact-key
    join misses those rows, so the accounts stop counting as active.
    Billing keys stay correct, so the NRR proxy is untouched."""
    from .model import ACTIVE_USER_THRESHOLD

    picked = [u for u in data.usage
              if u.active_users >= ACTIVE_USER_THRESHOLD
              and u.account_key not in exclude][:count]
    variants = {}
    planted = []
    for idx, u in enumerate(picked):
        variants[u.account_key] = (
            u.account_key.lower() if idx % 2 == 0 else u.account_key + " ")
        planted.append({"defect_class": "key-mismatch",
                        "account_id": u.account_key, "source": "usage"})
    new_usage = tuple(
        replace(u, account_key=variants[u.account_key])
        if u.account_key in variants else u
        for u in data.usage)
    return SourceData(data.crm, new_usage, data.billing), planted


def inject_grain_fanout(data: SourceData, count: int = 12,
                        copies: int = 2, exclude=frozenset()):
    """Duplicate the usage rows of the largest-pipeline accounts
    (user-grain rows leaking into an account-grain table). A naive
    join fans out to one joined row per usage row, and a row-level
    pipeline sum counts those accounts' pipeline `copies + 1` times."""
    by_pipeline = sorted(data.crm, key=lambda c: -c.pipeline_usd)
    picked = [c.account_id for c in by_pipeline
              if c.account_id not in exclude][:count]
    picked_set = set(picked)
    usage = list(data.usage)
    for u in data.usage:
        if u.account_key in picked_set:
            usage.extend([u] * copies)
    planted = [{"defect_class": "grain-fan-out", "account_id": a,
                "source": "usage"} for a in picked]
    return SourceData(data.crm, tuple(usage), data.billing), planted


def inject_currency_skew(data: SourceData, count: int = 10,
                         exclude=frozenset()):
    """Re-denominate billing rows into EUR / GBP: the stored amount
    becomes the foreign-currency amount (numerically smaller than the
    USD value). A naive sum that treats every amount as USD
    understates billing, so the NRR proxy reads low."""
    cands = [b for b in data.billing if b.account_key not in exclude][:count]
    conv = {}
    planted = []
    for idx, b in enumerate(cands):
        conv[b.account_key] = (
            BillingRow(b.account_key, b.amount * 5 // 6, "EUR") if idx % 2 == 0
            else BillingRow(b.account_key, b.amount * 4 // 5, "GBP"))
        planted.append({"defect_class": "currency-skew",
                        "account_id": b.account_key, "source": "billing"})
    billing = tuple(conv.get(b.account_key, b) for b in data.billing)
    return SourceData(data.crm, data.usage, billing), planted


INJECTORS = {
    "key-mismatch": inject_key_mismatch,
    "grain-fan-out": inject_grain_fanout,
    "currency-skew": inject_currency_skew,
}


def generate_dirty(seed: int = BASE_SEED,
                   n_accounts: int = DEFAULT_ACCOUNTS):
    """Clean sources + all three defect classes, on disjoint accounts."""
    data = generate_clean(seed, n_accounts)
    planted: list[dict] = []
    used: set[str] = set()

    data, p = inject_grain_fanout(data)
    planted += p
    used |= {x["account_id"] for x in p}

    data, p = inject_key_mismatch(data, exclude=frozenset(used))
    planted += p
    used |= {x["account_id"] for x in p}

    data, p = inject_currency_skew(data, exclude=frozenset(used))
    planted += p
    return data, planted
