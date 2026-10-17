"""Invariants of the Person 5 cost estimate (offline; no AWS or network access)."""

import unittest
from decimal import Decimal as D

from infra import estimate_person5_cost as cost


def total(rows):
    return sum(r["monthly_usd"] for r in rows)


class TestCoreEstimateIsUnchanged(unittest.TestCase):
    def test_documented_subtotals_still_hold(self):
        self.assertAlmostEqual(float(total(cost.estimate(50))), 16.6692, places=4)
        self.assertAlmostEqual(float(total(cost.estimate(100))), 17.0237, places=4)

    def test_every_row_is_quantity_times_rate_and_tagged(self):
        for students in (50, 100):
            for r in cost.estimate(students) + cost.additional(students) + cost.polling(students):
                with self.subTest(item=r["item"]):
                    self.assertEqual(r["monthly_usd"], r["quantity"] * r["unit_price_usd"])
                    self.assertTrue(r["source"].startswith("https://"))
                    self.assertIn(r["group"].split(":")[0], ("core", "additional", "sensitivity"))
                    self.assertTrue(r["basis"])

    def test_storage_row_flags_that_the_setup_script_creates_gp2(self):
        storage = cost.estimate(50)[1]
        self.assertEqual(storage["monthly_usd"], D("2.300"))  # still priced with the gp3 rate read on 1 Oct
        self.assertIn("gp2", storage["note"])
        self.assertIn("scripts/setup_new_account.py", storage["note"])


class TestAdditionalCosts(unittest.TestCase):
    def test_secrets_manager_endpoint_in_two_azs_is_listed(self):
        endpoint = cost.additional(50)[0]
        self.assertIn("interface VPC endpoint", endpoint["item"])
        self.assertEqual(endpoint["quantity"], D(1460))
        self.assertEqual(endpoint["monthly_usd"], D("14.60"))

    def test_endpoint_note_separates_the_template_from_the_live_account(self):
        endpoint = cost.additional(50)[0]
        self.assertNotIn("only if", endpoint["item"])  # the template on main defines it since PR #29
        self.assertNotIn("has none", endpoint["note"])
        self.assertIn("infra/vpc-core.yaml", endpoint["note"])
        self.assertIn("1 AZ", endpoint["note"])  # live state as reported by Person 1, not checked by us
        self.assertIn("7.30", endpoint["note"])

    def test_dynamodb_writes_follow_the_documented_assumptions(self):
        writes = next(r for r in cost.additional(50) if "writes" in r["item"])
        # 26,000 requests x 3 writes x 8 WRU = 624,000 WRU at $0.625 per million
        self.assertEqual(writes["quantity"], D("0.624"))
        self.assertEqual(writes["monthly_usd"], D("0.390000"))

    def test_costs_grow_with_students_except_fixed_items(self):
        small, large = cost.additional(50), cost.additional(100)
        self.assertEqual(small[0]["monthly_usd"], large[0]["monthly_usd"])  # endpoint
        self.assertEqual(small[4]["monthly_usd"], large[4]["monthly_usd"])  # alarm
        self.assertGreater(large[1]["monthly_usd"], small[1]["monthly_usd"])

    def test_total_is_well_above_the_first_partial_subtotal(self):
        # The first estimate (about $16.67) omitted the endpoint, DynamoDB, secret calls, alarm and logs.
        self.assertGreater(total(cost.estimate(50)) + total(cost.additional(50)), D("30"))


class TestPollingSensitivity(unittest.TestCase):
    def test_request_count_matches_a_15_second_poll(self):
        requests = cost.polling(50)[0]
        self.assertEqual(requests["quantity"], D(104000))  # 433.3 student-hours x 240 polls/hour
        self.assertEqual(requests["group"], "sensitivity: frontend polling")

    def test_polling_is_a_sensitivity_not_part_of_the_base_total(self):
        base = total(cost.estimate(50)) + total(cost.additional(50))
        self.assertGreater(total(cost.polling(50)), 0)
        self.assertLess(total(cost.polling(50)), base)


if __name__ == "__main__":
    unittest.main()
