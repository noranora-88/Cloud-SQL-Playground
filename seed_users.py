"""CLI entrypoint for seeding demo users into DynamoDB sqlpg-users table."""

import os
import sys

# Ensure root is in sys.path
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from lambdas.login.seed_users import USERS, build_user, seed_users  # noqa: E402

if __name__ == "__main__":
    seed_users()