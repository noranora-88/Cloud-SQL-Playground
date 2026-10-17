import re
import unittest

from lambdas.login import seed_users


class FakeTable:
    def __init__(self, existing=None):
        self.items = {item["email"]: item for item in (existing or [])}
        self.puts = []

    def get_item(self, Key):
        item = self.items.get(Key["email"])
        return {"Item": item} if item else {}

    def put_item(self, Item):
        self.puts.append(Item)
        self.items[Item["email"]] = Item


class SeedUsersTests(unittest.TestCase):
    def test_build_user_has_required_fields_and_valid_id(self):
        item = seed_users.build_user("student1@test.com", "student")
        self.assertEqual(item["email"], "student1@test.com")
        self.assertEqual(item["role"], "student")
        self.assertRegex(item["user_id"], re.compile(r"^[0-9a-f]{12}$"))
        self.assertTrue(item["password_hash"])
        self.assertEqual(len(item["salt"]), 32)
        self.assertTrue(item["created_at"].endswith("+00:00"))

    def test_seed_creates_all_four_users(self):
        table = FakeTable()
        results = seed_users.seed_users(table)
        self.assertEqual(len(table.puts), 4)
        self.assertEqual([status for _, status in results], ["seeded"] * 4)
        self.assertEqual(
            {item["role"] for item in table.puts}, {"student", "admin"}
        )

    def test_seed_does_not_overwrite_existing_user(self):
        existing = {
            "email": "student1@test.com",
            "user_id": "aaaaaaaaaaaa",
            "role": "student",
        }
        table = FakeTable([existing])
        results = seed_users.seed_users(table)
        self.assertEqual(len(table.puts), 3)
        self.assertEqual(results[0], ("student1@test.com", "existing"))
        self.assertEqual(table.items["student1@test.com"], existing)


if __name__ == "__main__":
    unittest.main()
