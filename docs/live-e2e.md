# Repeatable live API check

`tests/run_live_e2e.py` calls the deployed API Gateway over HTTPS. Run it only while
the Learner Lab is open, with a dedicated demo account whose playground can be
created, reset, and deleted. It refuses to proceed if that account already has
an active session. The script does not call AWS APIs directly.
It requires a deployed Router with the missing-session `404` fix merged in
PR #27. Confirm that deployment before running it. A `409` can mean an
existing session is busy, so the script stops rather than treating it as
an empty account.

Set `E2E_EMAIL` and `E2E_PASSWORD` in your shell, then run:

```bash
python tests/run_live_e2e.py --run
```

Use `--base-url https://...` for another deployment. No password is stored in
the repository. The script does not print the password, JWT, or presigned S3
URL. It prints each HTTP status and API Gateway request ID for the report.
Each result line also has `seconds`, the wall time of that request.
The Router Lambda has a 15 s timeout, so report any step that takes more than a
few seconds.

The check covers login, authentication failures, session creation, datasets,
import, schema metadata, SQL, history, share, upload URL, identity spoofing,
reset, and teardown. When the API lists `company` in `GET /datasets` with
`row_counts`, it also runs `import company` and `reset company` (the largest
dataset) just before `reset school`; against an API without `company` these
two steps are skipped. It changes the dedicated account's schema. The share
snapshot persists in DynamoDB after the session is deleted; the API currently
has no route to remove it.

If a step fails after session creation, the script leaves the playground for
inspection and exits with a nonzero status. Check the reported request ID and
clean up deliberately. It does not run when `--run` or either environment
variable is missing.
