# Person 6 — SQL workspace redesign (2026-10-12)

Owner: Person 6, Anicha289 (the name supplied by Person 3). Prepared by Person 3 @thanapat6954. This branch is `per6-ui-redesign`, based on main `a91a0f4`. It separates the already validated frontend work from the combined draft PR #39; no runtime frontend code changed during the split.

## Delivered

- Dashboard-style layout: dark global navigation, light SQL workspace, new Login, consistent SVG icons and locally served Inter/Noto Sans Thai fonts.
- Results/ER tabs with arrow/Home/End navigation; schema opens after import and results after query execution.
- Desktop/mobile layout with collapsible table explorer on narrow screens.
- Existing login/auth rejection, per-account drafts, History reuse, reset/delete confirmation, Share, CSV and backend-confirmed expiry behavior preserved.
- Thai mock row and CSV text/BOM checks; mock ALTER USER rejection aligned with PR #36. Mock behavior is not live security evidence.
- DESIGN.md and screenshots documenting the implementation.

## Validation reused from the unchanged frontend

The frontend runtime/test files are identical to validated commit `b0e9a49` in PR #39. Main's intervening PR #29 changes concern deployment/infra/setup tests, not this frontend. Documentation links were adjusted so this branch can be reviewed/merged independently of Person 3's branch.

| Check | Result / limit |
|---|---|
| Frontend unit | 10/10 |
| Edge browser | 9/9 mock, remote requests blocked |
| Production build | Passed; Monaco chunk remains large |
| npm audit | 0 vulnerabilities at validation time |
| CSV | Thai bytes/BOM and download event/filename verified; actual disk saving and Excel opening remain Pending |
| AWS/live API/deploy | Not run |

## Remaining for Person 6

As requested in [PR #24](https://github.com/dewdew978/Cloud-AWS/pull/24#issuecomment-6108705936): review the new UI, test ordinary desktop/mobile browsers and Thai CSV files, then connect to the real API when the confirmed Lab environment is ready. Coordinate frontend URL/build/CORS/deployment with Person 1. VITE configuration changes require rebuilding. Clipboard may be unavailable on the historical HTTP S3 website; the visible share link remains selectable.

Person 3's security status and live execution checklist are in the separate `per3-security-test-followup` branch. A mock pass does not complete live JWT/CORS/isolation or natural idle expiry.

No AWS changes, backend/infra changes, registration activation, slides or video recording. The original folder and its untracked files remain excluded.

## Mock screenshots

![Login](../frontend/docs/screenshots/login-desktop.png)
![Editor](../frontend/docs/screenshots/editor-desktop.png)
[ER diagram](../frontend/docs/screenshots/schema-desktop.png) · [Mobile](../frontend/docs/screenshots/editor-mobile.png)
