# Admin Dashboard

## Deployment status — 21 October 2026

Deployed Main Lambda and the three protected Admin routes to account 540712150684 in us-east-1. Production frontend uploaded to the existing `sqlpg-web-2026` S3 website: http://sqlpg-web-2026.s3-website-us-east-1.amazonaws.com . This is the existing HTTP website endpoint; HTTPS/CloudFront was not configured by this deployment (CloudFront inventory access was denied).

Live API verification passed 14 checks, including admin login, both lists, validation 400, student creation 201, duplicate 409, new-account login, student admin denial 403, anonymous 401 and existing health/dataset routes. The temporary test student was removed with a conditional delete and its absence verified. Live browser checks passed admin login, real API banner, list loading, creation-form visibility, `/admin` reload and logout, with no page errors.

Rollback: original Main Lambda code/configuration preserved as published Version `1`; previous website files copied to `s3://sqlpg-data-2026/deployments/admin/20261021/frontend-backup/`. Old hashed assets remain in the website bucket. Deployment evidence and package checksums are in local `build/admin-deploy-20261021/`. No Git commit/push, RDS start, Cleanup invocation or IAM changes were performed. Simulator checks allowed the required DynamoDB actions and reading the JWT secret; live Admin calls also confirmed the necessary runtime access.

The dashboard supports `/admin` and three protected endpoints:

- `GET /admin/users?limit=25&cursor=...`
- `GET /admin/playgrounds?limit=25&cursor=...`
- `POST /admin/users` with JSON `{ "email": "student@example.com", "password": "initial password" }`.

Creation normalizes email to lowercase, validates an ASCII email up to 254 characters (local part up to 64), accepts passwords of 8–128 characters, and rejects extra fields such as `role`. All new accounts are Students. The server creates a 12-hex user ID and hashes the password with the existing PBKDF2-HMAC-SHA256 helper and a fresh salt. Conditional PutItem prevents overwriting an existing normalized email under concurrent requests. Success is 201 with `{ "user": { ...public fields } }`; duplicate is 409. No password, hash or salt is returned. No playground is provisioned at account creation; the student creates it after login. Only actor/target user IDs are recorded in the creation audit log.

The form clears its password field after every attempt and shows the returned account immediately. Initial password delivery is handled outside the app; this version has no invitation email, forced password change or password-reset flow. Mock-created accounts are in-memory UI fixtures and disappear after a full reload; AWS accounts are persisted in DynamoDB when deployed.

Response: `{ "items": [...], "next_cursor": null | "opaque cursor" }`.
`limit` is 1–100 evaluated records, default 25. A DynamoDB scan page can contain no playground rows while still returning a cursor (share records are excluded). Scan order is not guaranteed and concurrent updates can change subsequent pages; this is not a point-in-time export.

All endpoints verify the signed JWT themselves, then read the account by its signed email with `ConsistentRead=True`. The stored user ID must match the token; current role must be `admin`; `enabled=false` or `status=DISABLED` denies access. No role is trusted from browser storage or a user-provided header. Missing/invalid JWT is 401; an ineligible account is 403. DynamoDB failure is 500 with sanitized text, never permission granted by default.

Only allowlisted public fields are read by the list scan and returned. Password hashes, salts, secrets, SQL history, leases and share contents are excluded. The browser role hint only controls navigation. Sign in again after updating a user's role to refresh that hint; backend changes take effect on the next API call regardless of the hint.

## Local preview

Run the frontend dev server in mock mode. Mock-only accounts: `admin@test.com`, `student1@test.com`, `student2@test.com`, password `Demo#2026`. These are UI fixtures, not AWS credentials or proof of live deployment. Admin login opens `/admin`; student login continues to Editor. No account editing, deletion or cleanup controls are included.

## Deployment checklist

Changes are prepared on `features/admin`; no live AWS changes are made by this feature's tests.

1. Package and deploy Main Lambda with the updated `app.py` and `lambdas/admin/` included. Follow the existing packaging process; do not deploy only the new handler. Preserve current environment and VPC settings. Both `USERS_TABLE` and `PLAYGROUNDS_TABLE` must be present.
2. Verify the Lambda execution role can `dynamodb:GetItem` and `dynamodb:PutItem` on the users table and `dynamodb:Scan` on both tables. Do not broaden shared Learner Lab policies blindly; lab-managed policies may be unreadable. These APIs need no RDS start, Secrets Manager changes or new endpoints.
3. Add the two GET routes and POST route above to the existing HTTP API, target its Main Lambda integration, and set `AuthorizationType=CUSTOM` with the existing JWT Authorizer. They are also included in `PROTECTED_ROUTES` for new-account setup. Do not run the whole new-account setup script solely to update these routes; it also manages other resources.
4. Build and deploy the frontend with the existing production API URL and `VITE_USE_MOCK=false`. Ensure SPA fallback serves `/admin` on reload.
5. Check anonymous 401, student 403, admin 200, revoked admin 403, safe fields, and pagination using real accounts. Never print passwords, JWTs or secret values in evidence.

Audit on 21 October 2026: account 540712150684, us-east-1; Main Lambda `test-infra-lambda`; `LabRole`; RDS stopped. Cleanup was enabled with `DRY_RUN=false`; this feature does not invoke or change it. Full effective LabRole permissions remain unverified because access to some Lab-owned policies is explicitly denied.

## Verification

- Backend: admin, authorizer, login, auth utilities, setup and request-validation suites pass (53 tests, offline AWS mocks), including hashing, validation, atomic duplicate prevention, student denial, new-account login integration and sanitized write errors.
- Frontend: all Vitest suites pass (53 tests).
- Browser: 4 mock UI scenarios pass (admin desktop/mobile, student including spoofed client role, anonymous redirect, creation and duplicate handling). One HTTP-intercepted scenario passes for pagination, retry and revocation. Creation screenshots reviewed on desktop/mobile.
- Production build and existing bundle budgets pass. Desktop and mobile screenshots reviewed.
- A separate code review found no high/medium-priority findings. Live deploy and Lambda-role Scan permissions still require verification; browser fixtures are not live AWS evidence.

Browser commands from `frontend`: `npx playwright test --config playwright.admin.config.js` and `npx playwright test --config playwright.admin-network.config.js`. Install the Playwright browser version required by the project, or set `PW_EXECUTABLE_PATH` to an existing compatible Chromium executable.
