# Security test results

Date: 2026-09-29  
Region: `us-east-1`  
Account: AWS Academy Learner Lab  
Result: **8/8 scenarios passed**

The API Gateway URL listed in `infra/resources.md` does not currently expose the
expected routes: `/auth/login` and `/api/playground/create` return 404, while
`/health` returns 400. The tests therefore invoked the deployed `sqlpg-login`
and `sqlpg-authorizer` functions directly with HTTP API payload-2.0-shaped
events. API Gateway status codes shown below are the expected integration
behavior once the authorizer is wired with simple responses.

| Case | Invocation and observed result | Expected gateway result | Status |
| --- | --- | --- | --- |
| No `Authorization` header | Authorizer returned `{"isAuthorized": false}` | 401 | Pass |
| Garbage token (`Bearer abc`) | Authorizer returned `{"isAuthorized": false}` | 403 | Pass |
| Expired HS256 token | Authorizer returned `{"isAuthorized": false}` | 403 | Pass |
| Token signed with a different key | Authorizer returned `{"isAuthorized": false}` | 403 | Pass |
| `alg=none` token | Authorizer returned `{"isAuthorized": false}` | 403 | Pass |
| Forged `x-user-id` with a valid token | Authorizer ignored the supplied identity header and returned the token owner's `user_id` (`6a6c6fef64d2`) in trusted context | Token owner remains authoritative | Pass |
| Wrong password | Login returned 401 and `UNAUTHORIZED` | 401 | Pass |
| Wrong email | Login returned the same status and generic body as a wrong password | 401 without account enumeration | Pass |

## Reproduction

Run from an authenticated AWS environment with `boto3` and `PyJWT` installed:

```bash
python tests/run_aws_security_tests.py
```

The script reads the signing key into memory from Secrets Manager only to create
the expired-token fixture. It never prints or writes the secret or any JWT. The
repository unit suite also passed all 19 tests after the Auth/Provisioning
identity-contract alignment.

## Follow-up after API Gateway wiring

Repeat these cases through the public API URL to verify the final 401/403 mapping
and header overwrite behavior at the complete API Gateway-to-ALB boundary. That
integration is intentionally outside Person 3's resource scope.
