"""Core model: three source tables and the GTM source-of-truth join.

Sources (all synthetic, seeded):

* CRM     -- one row per account: canonical account_id, pipeline,
             baseline ARR. The system of record for account identity.
* Usage   -- product usage at ACCOUNT grain: one row per account,
             keyed by account_key, carrying active_users.
* Billing -- one row per account, keyed by account_key, carrying an
             amount and the currency that amount is denominated in.

The source-of-truth model joins usage and billing onto CRM by key.
Money is integer dollars throughout -- no floats in stored amounts,
no wall clock, no timestamps at all in this kit.
"""
from __future__ import annotations

from dataclasses import dataclass

# The exactly-three defect classes this kit detects. Orphan rows are
# NOT a defect class here: the orphan rate is only a threshold inside
# the join contract (see detect.check_contract).
DEFECT_CLASSES = [
    "key-mismatch",
    "grain-fan-out",
    "currency-skew",
]

# Fixed FX table as exact integer ratios (numerator, denominator):
# convert with amount * num // den. Amounts in this kit are chosen
# divisible so conversion is exact in both directions.
FX_TO_USD = {
    "USD": (1, 1),
    "EUR": (6, 5),   # 1 EUR = 1.20 USD
    "GBP": (5, 4),   # 1 GBP = 1.25 USD
}

QUOTA_USD = 5_000_000        # pipeline quota the coverage KPI reads against
ACTIVE_USER_THRESHOLD = 5    # an account is "active" at >= 5 active users

# Join-contract thresholds: publish is refused above either rate.
MAX_FANOUT_RATE = 0.02
MAX_ORPHAN_RATE = 0.02


def normalize_key(key: str) -> str:
    """Canonical account key: trimmed and upper-cased."""
    return key.strip().upper()


@dataclass(frozen=True)
class CrmRow:
    account_id: str
    account_name: str
    segment: str
    pipeline_usd: int
    baseline_arr_usd: int


@dataclass(frozen=True)
class UsageRow:
    account_key: str
    active_users: int
    sessions: int


@dataclass(frozen=True)
class BillingRow:
    account_key: str
    amount: int          # denominated in `currency`, NOT necessarily USD
    currency: str


@dataclass(frozen=True)
class SourceData:
    crm: tuple
    usage: tuple
    billing: tuple


@dataclass(frozen=True)
class JoinedRow:
    account_id: str
    pipeline_usd: int
    baseline_arr_usd: int
    active_users: int
    billing_amount: int  # as stored (raw currency units on the naive join)
