"""gtm-data-foundation-join-kit: a GTM source-of-truth join model.

Synthetic CRM, product-usage, and billing tables joined into one
model, three join defect classes priced in the KPIs they bend, and
a join contract that refuses to publish a fanned-out model.
Stdlib only, deterministic, no network.
"""
from .model import DEFECT_CLASSES
from .generator import generate_clean, generate_dirty
from .detect import check_contract, clean_sources, find_defects
from .metrics import build_joined_rows, compute_kpis, impact_table

__all__ = [
    "DEFECT_CLASSES",
    "generate_clean",
    "generate_dirty",
    "find_defects",
    "clean_sources",
    "check_contract",
    "build_joined_rows",
    "compute_kpis",
    "impact_table",
]
