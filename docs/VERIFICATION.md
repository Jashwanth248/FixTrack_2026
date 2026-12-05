# Final candidate verification

Executed December 4, 2026 Pacific (December 5 UTC), Python 3.12 / Django 5.2.18 / SQLite.
Source: final-review changes based on main `8ee5b3b6eb56779f3bfc3f74efad383d40bac420`.
The GitHub PR checks identify the exact candidate commit and remote CI result; these are
local results, not a claim of a merged-main run or human acceptance.

| Check | Measured result |
|---|---|
| Django full suite under branch coverage | 77 tests passed in 18.951s; 0 failures/errors/expected failures |
| Core branch coverage | forms 96%, services 91%, views 98%; combined 95% (80% gate) |
| Django system check | No issues |
| Migration drift check | No changes detected |
| Existing-database upgrade | AuditMigrationTests passed; legacy ticket/history preserved |
| Backup tooling | 11 unittest tests passed |
| flake8 | tools/ passed; application-wide lint is not claimed |
| Bandit | Passed; test fixtures excluded as in CI; no security findings |
| Diff whitespace check | Passed |

New regression tests cover allowed/invalid locations without writes, combined filters and
pagination within role boundaries, query counts across 1 and 20 dashboard rows, role/name
snapshots, legacy history, reassignment and a populated-schema upgrade. Existing workflow,
cancellation, CSRF, escaping, stale-form and atomic rollback tests continue to pass.
All six previous expected failures are now ordinary passing acceptance tests. The configured
AcceptanceRunner makes any future expected failure produce a failing test exit status.

Run the commands in `.github/workflows/` for reproducible checks. The demo script is covered
by DemoScriptTests; an interactive browser rehearsal of this revision is still needed.
Pending human/NFR checks are listed in TRACEABILITY.md. No new browser, load, multi-process
stress, timed usability, second-machine restore, production-readiness or team-approval claim
is made. Historical October evidence below does not establish those checks for this revision.

---
## Historical evidence (October 2026)

# Initial prototype verification

Executed October 23, 2026. This records development checks, not team acceptance or production certification.

## Automated application checks

Environment: Python 3.12, Django 5.2.18, SQLite.

- `python manage.py test`: **23 tests passed**.
- `python manage.py check`: no issues.
- `python manage.py makemigrations --check --dry-run`: no changes detected.
- Initial migrations and `seed_demo` completed successfully on a new local database.

The test suite covers the complete workflow, role and ownership restrictions, invalid state transitions, inactive accounts, malformed input, filtered pagination, escaped HTML, missing CSRF tokens, login throttling, idle expiry, stale form rejection, and transactional rollback when history persistence fails. Rollback tests inject a database error; they do not simulate a physical disk failure. Stale-update tests are sequential; simultaneous multi-process contention is not measured.

## Browser smoke check

Playwright 1.51.0 with Chromium 134.0.6998.35, using a local Django server and fictional seeded users:

1. Signed in as requester and submitted a new electrical issue.
2. In a separate administrator session, assigned `worker` and raised priority to High.
3. In a separate worker session, started work and resolved it with a repair note.
4. Refreshed the requester page and verified the resolution and five history entries.
5. Confirmed another requester's direct link receives HTTP 403.
6. Checked request-detail screens at 390px width for horizontal overflow.
7. Visually inspected desktop dashboard, review page, and mobile resolved-request page screenshots.

Outcome: passed. A missing full-width plus glyph on the new-request button was replaced with a standard plus. Browser test dependencies are development-only and are not needed to run the application.

## Remaining checks

The SRS's load/latency, timed usability, Firefox, full keyboard accessibility, measured backup/restore, coverage percentage, production HTTPS, and simultaneous-write stress targets remain pending. See TRACEABILITY.md. The CI workflow repeats the three application commands on pushes and pull requests; its remote run result is separate from these local results.
