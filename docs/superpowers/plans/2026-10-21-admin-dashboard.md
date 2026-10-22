# Read-only Admin Dashboard

Implement on the existing `features/admin` branch as requested. No commits or pushes.

Scope: two paginated GET endpoints, `/admin/users` and `/admin/playgrounds`, and a React `/admin` page. No account mutations or cleanup controls. Use existing Lambda, DynamoDB tables, and frontend design.

1. Add offline security tests in `tests/test_admin.py`: missing/forged token, student, revoked admin, disabled/missing/mismatched account, safe field projection, pagination and errors. Run failing tests before implementation.
2. Add `lambdas/admin/handler.py` with lazy DynamoDB resources; fresh strongly consistent account authorization on every call; strict bounded cursors and public field allowlists. Wire `app.py` before session lease routing so administrators need no playground.
3. Add the two protected routes to `scripts/setup_new_account.py`. Document required `GetItem` and `Scan` permissions without modifying shared LabRole.
4. Add frontend role hint storage (never an authorization boundary), admin-only navigation, API methods, `/admin` page with loading/empty/error/retry/pagination, and a mock admin account. Match existing React/CSS patterns.
5. Verify backend tests, frontend tests/build, and browser scenarios for admin vs student and pagination. Document deployment steps. Keep changes local until reviewed; do not alter the live AWS deployment during feature development.

AWS audit: account 540712150684, us-east-1. Main `test-infra-lambda`, `sqlpg-users` and `sqlpg-playgrounds`, role `LabRole`. No admin routes. RDS stopped; no RDS start needed. Cleanup enabled and DRY_RUN=false: do not invoke or change it. Lab-owned policy inspection is partially denied; effective Lambda Scan permission remains unverified.
