import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from gtm_join_kit.detect import check_contract, clean_sources, find_defects
from gtm_join_kit.generator import INJECTORS, generate_clean, generate_dirty
from gtm_join_kit.metrics import build_joined_rows, compute_kpis, impact_table
from gtm_join_kit.model import (DEFECT_CLASSES, BillingRow, CrmRow,
                                SourceData, UsageRow)


def kpis(data):
    return compute_kpis(build_joined_rows(data))


class TestGenerator(unittest.TestCase):
    def test_deterministic(self):
        self.assertEqual(generate_clean(), generate_clean())

    def test_clean_has_no_findings_and_publishes(self):
        clean = generate_clean()
        self.assertEqual(find_defects(clean), [])
        self.assertTrue(check_contract(clean)["publishable"])

    def test_clean_grain_is_one_row_per_account(self):
        clean = generate_clean()
        self.assertEqual(len(clean.usage), len(clean.crm))
        self.assertEqual(len(clean.billing), len(clean.crm))
        self.assertTrue(all(b.currency == "USD" for b in clean.billing))


class TestPerClass(unittest.TestCase):
    def test_exact_recovery_and_restoration(self):
        clean = generate_clean()
        truth = kpis(clean)
        for cls, injector in INJECTORS.items():
            with self.subTest(cls=cls):
                dirty, planted = injector(clean)
                found = [f for f in find_defects(dirty) if f["defect_class"] == cls]
                self.assertEqual(len(found), len(planted))
                self.assertEqual(kpis(clean_sources(dirty)), truth)

    def test_distortion_directions(self):
        rows = {r["defect_class"]: r for r in impact_table()}
        self.assertLess(rows["key-mismatch"]["distortion"], 0)
        self.assertEqual(rows["key-mismatch"]["kpi"], "active_accounts")
        self.assertGreater(rows["grain-fan-out"]["distortion"], 0)
        self.assertEqual(rows["grain-fan-out"]["kpi"], "pipeline_coverage")
        self.assertGreater(rows["grain-fan-out"]["distortion_pct"], 0)
        self.assertLess(rows["currency-skew"]["distortion"], 0)
        self.assertEqual(rows["currency-skew"]["kpi"], "nrr_proxy")


class TestContract(unittest.TestCase):
    def test_fanout_blocks_and_cleaning_unblocks(self):
        clean = generate_clean()
        dirty, _ = INJECTORS["grain-fan-out"](clean)
        verdict = check_contract(dirty)
        self.assertFalse(verdict["publishable"])
        self.assertGreater(verdict["fanout_rate"], verdict["max_fanout_rate"])
        self.assertTrue(check_contract(clean_sources(dirty))["publishable"])

    def test_orphan_rate_blocks(self):
        clean = generate_clean()
        orphans = SourceData(
            clean.crm,
            clean.usage + tuple(UsageRow(f"ORPH-{i:03d}", 9, 20)
                                 for i in range(1, 21)),
            clean.billing)
        verdict = check_contract(orphans)
        self.assertFalse(verdict["publishable"])
        self.assertGreater(verdict["orphan_rate"], verdict["max_orphan_rate"])
        # Orphans are a contract threshold only, never a defect class.
        self.assertEqual(find_defects(orphans), [])


class TestCombined(unittest.TestCase):
    def test_combined_recovery_and_restoration(self):
        clean = generate_clean()
        dirty, planted = generate_dirty()
        self.assertEqual(len(find_defects(dirty)), len(planted))
        self.assertEqual(kpis(clean_sources(dirty)), kpis(clean))
        self.assertFalse(check_contract(dirty)["publishable"])


class TestScopeAndMetrics(unittest.TestCase):
    def test_exactly_three_classes(self):
        self.assertEqual(DEFECT_CLASSES,
                         ["key-mismatch", "grain-fan-out", "currency-skew"])

    def test_hand_fixture(self):
        fixture = SourceData(
            crm=(CrmRow("A", "Account A", "smb", 100_000, 10_000),
                 CrmRow("B", "Account B", "smb", 50_000, 10_000),
                 CrmRow("C", "Account C", "smb", 50_000, 10_000)),
            usage=(UsageRow("A", 10, 40), UsageRow("B", 0, 0),
                   UsageRow("C", 7, 21)),
            billing=(BillingRow("A", 11_000, "USD"),
                     BillingRow("B", 10_000, "USD"),
                     BillingRow("C", 9_000, "USD")),
        )
        m = kpis(fixture)
        self.assertEqual(m["pipeline_coverage"], 0.04)
        self.assertEqual(m["active_accounts"], 2)
        self.assertEqual(m["nrr_proxy"], 1.0)

    def test_no_network_or_secrets_in_source(self):
        root = Path(__file__).parent.parent
        banned = ["socket", "urllib", "requests", "http.client", "api_key", "password"]
        for py in root.rglob("*.py"):
            if "tests" in py.parts:
                continue
            text = py.read_text().lower()
            for word in banned:
                self.assertNotIn(word, text, f"{word} found in {py.name}")


if __name__ == "__main__":
    unittest.main()
