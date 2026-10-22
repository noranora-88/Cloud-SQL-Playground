# Add student accounts from Admin

Extend the existing features/admin working tree; preserve existing uncommitted work. No AWS mutations, commits or pushes during local development.

1. Write failing tests for POST /admin/users: signed/current admin only, strict email/password validation, reject role injection, conditional insert and safe response.
2. Extend lambdas/admin/handler.py using shared PBKDF2 hashing and fresh salt. Return 201 public user or 409 duplicate. Add protected setup route; no RDS actions.
3. Extend frontend API and Admin page with email and initial password form, pending state, submit guard, error/success status, cleared password after attempts, immediate safe row update and deduplication. Keep existing styles and mobile behavior.
4. Extend mock fixtures and tests for creation, duplicate, password clearing, student denial and login with a new account. Mock-created accounts remain in memory, never presented as AWS persistence.
5. Run backend suites, frontend tests/build/budgets, browser scenarios and security review. Document PutItem permission and deployment route changes. Deliver verified local changes on features/admin.
