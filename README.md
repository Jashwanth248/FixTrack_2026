# FixTrack

A campus maintenance request prototype for MSCS 2101, Group G4.

**Final presentation candidate — December 4, 2026.** This is a local classroom prototype. Use fictional data only.

## Start here for class

1. Run the app using the instructions below.
2. Open **http://127.0.0.1:8000/review/** for the presentation page: workflow, architecture, requirements, roles, risk, and questions.
3. Follow [the live demo guide](docs/DEMO.md): step-by-step setup and the role-permission demo script (studentA, studentB, admin, workerA, workerB).
4. Use [the final requirements](docs/FINAL_REQUIREMENTS.md), [architecture](docs/ARCHITECTURE.md), and [requirement status](docs/TRACEABILITY.md) for Q&A.

## Run on macOS or Linux

Requires Python 3.12+ and Git. No Node, cloud account, or external API is required.

```bash
git clone https://github.com/Jashwanth248/FixTrack_2026.git
cd FixTrack_2026
python3 -m venv ftenv
source ftenv/bin/activate
python -m pip install -r requirements.txt
echo 'FIXTRACK_DEMO_PASSWORD=<team demo password>' > .env
python manage.py migrate
python manage.py seed_demo
python manage.py runserver 127.0.0.1:8000
```

Open **http://127.0.0.1:8000**. All five demo accounts use the password in your git-ignored `.env` file. Replace `<team demo password>` with the password the team shared privately; it is never committed (SRS NFR-06). Never use a real university password.

Windows: use `py -3.12 -m venv ftenv`, then `ftenv\Scripts\activate`, followed by the same `python` commands. Create the `.env` file with `Set-Content .env 'FIXTRACK_DEMO_PASSWORD=<team demo password>'`.

| Username | Role | Demo purpose |
|---|---|---|
| studentA | Requester | Submit, track and cancel own reports |
| studentB | Requester | Demonstrate another student's access restrictions |
| admin | Administrator | See all requests, assign workers, set priority |
| workerA | Worker | Start and resolve assigned work |
| workerB | Worker | Demonstrate unassigned-worker restrictions |

`admin` is an application role, not a Django superuser. The seed creates six fictional submitted requests so the dashboard has sample content immediately. The demo locations can be typed as free text. The seed command refuses to overwrite existing accounts. For a fresh disposable demo, stop the server, rename `db.sqlite3` to a backup outside this repository, then run migrate and seed again. Do not reset during a presentation or while another person is using the app.

After initial installation, the app runs offline: styles and diagrams are bundled locally. Start the server again with the virtual environment active on presentation day. Django's development server is for localhost only; do not expose this demo to the internet.

## What works

- Requester, administrator, and worker access.
- Reports with a typed building and room, category, and description.
- Dashboards with latest activity and actor role, four combined filters, and 20-row pagination.
- Assignment/reassignment, priority, start work, and resolution notes.
- One open job per worker: a worker with an Assigned or In Progress request cannot be given another.
- Requesters can cancel their own request before work starts.
- Recorded history with actor-role snapshots and worker names, server-side access control, and stale-form rejection.
- CSRF protection, escaped user text, password hashing, idle-session timeout, and persistent basic login throttling.

The state sequence is **Submitted → Assigned → In Progress → Resolved**. Only the current assigned worker can start or resolve. An administrator can reassign unresolved work but cannot resolve it. The owner can cancel a request while it is Submitted or Assigned. Resolved and Cancelled requests are read-only, and the assigned worker can still view them.

## Verify

```bash
python manage.py test
python manage.py check
python manage.py makemigrations --check --dry-run
```

See [verification evidence](docs/VERIFICATION.md) for executed checks and remaining quality targets. Tests use a temporary database and do not modify your demo data.

## Team

| Member | Roles |
|---|---|
| Shiva Keerthi Putluri | Project Manager / Leader; UI/UX Designer; Software Engineer / Programmer |
| Jashwanth Bheema | Assistant Project Manager; Software Engineer / Programmer |
| Meghdeep Jana | Quality Assurance & Documentation; Software Engineer / Programmer |

## Scope and AI disclosure

Photos, email, SSO, reopening, public account registration, and production deployment are outside this phase. Team review of generated work is pending. [AI provenance](docs/AI_PROVENANCE.md) records assistance and review limitations. The project is a course demonstration and has no university endorsement or integration.

## Updating an existing checkout for the final

After the final-review pull request is merged, stop the local server, back up `db.sqlite3`
outside the repository, pull main, activate your environment, and run:

```bash
python -m pip install -r requirements.txt -r requirements-dev.txt
python manage.py migrate
python manage.py test
python manage.py runserver 127.0.0.1:8000
```

Do not run `seed_demo` again on an existing database. Migration 0003 preserves tickets and
history; old roles display “Role not recorded” because their historical value is unknown.
A fresh demo seed creates six fictional requests.
See [final presentation notes](docs/FINAL_PRESENTATION.md) for a 25-minute talk and 15-minute Q&A.
