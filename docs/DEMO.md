# FixTrack live demo: role permissions and request tracking

This guide runs the FixTrack web portal on your own computer and walks through the class demo. The demo shows three roles (student, worker, administrator) working on the same requests, and shows that each person can only see and change what their role allows.

Everything runs locally. Use fictional data only.

## 1. One-time setup

You need **Python 3.12 or newer** and **Git**. No Node, database server, cloud account or internet connection is needed after installing.

### macOS / Linux

```bash
git clone https://github.com/Jashwanth248/FixTrack_2026.git
cd FixTrack_2026
python3 -m venv ftenv
source ftenv/bin/activate
python -m pip install -r requirements.txt
echo 'FIXTRACK_DEMO_PASSWORD=<team demo password>' > .env
python manage.py migrate
python manage.py seed_demo
```

### Windows (PowerShell)

```powershell
git clone https://github.com/Jashwanth248/FixTrack_2026.git
cd FixTrack_2026
py -3.12 -m venv ftenv
ftenv\Scripts\activate
python -m pip install -r requirements.txt
Set-Content .env 'FIXTRACK_DEMO_PASSWORD=<team demo password>'
python manage.py migrate
python manage.py seed_demo
```

**The demo password lives in a `.env` file, not in the repository.** Replace `<team demo password>` in the command above with the password the team shared privately. The `.env` file is git-ignored, so it never gets committed (SRS NFR-06). If you forget this step, `seed_demo` stops with "No demo password found" and creates nothing.

`seed_demo` creates the five demo accounts and six fictional Submitted requests, so the dashboard has content immediately. All five accounts use the password from `.env`. Use it only for these fictional local accounts, and never use a real university password.

| Username | Role | Shown in the app as |
|---|---|---|
| `studentA` | Requester (student) | Student A |
| `studentB` | Requester (student) | Student B |
| `admin` | Administrator | Admin |
| `workerA` | Maintenance worker | Worker A |
| `workerB` | Maintenance worker | Worker B |

## 2. Start the portal

From the `FixTrack_2026` folder, with the `ftenv` virtual environment active (`source ftenv/bin/activate`, or `ftenv\Scripts\activate` on Windows):

```bash
python manage.py runserver 127.0.0.1:8000
```

Open **http://127.0.0.1:8000** and keep the terminal open during the demo. Stop the server with `Ctrl+C`.

### Optional: rehearse automatically first

This runs the whole demo script below against a temporary test database. It does not touch your demo data:

```bash
python manage.py test maintenance.tests.DemoScriptTests
```

`OK` means every step below behaves as described.

## 3. Browser setup: one session per person

All tabs in one browser profile share a single login. Pick one option:

- **Side by side (best for an audience):** open five separate browser sessions, one per account. For example, use five Chrome profiles, or Firefox Multi-Account Containers, or a mix such as Chrome, a Chrome profile, Firefox and Firefox private. (Incognito/private windows of the *same* browser share one session with each other, so only one of them counts.)
- **Simplest:** use one window and click **Sign out** (top right) before signing in as the next person.

Each page shows who is signed in and their role in the top-right corner.

## 4. The demo script

On a fresh database, the sample requests are already listed. Find the projector at Library Room 204 for studentA and the sink at Science Hall Room 110 for studentB. Use the ticket IDs shown on screen.

### Step 1: studentA creates a fresh request

1. Sign in as **studentA**.
2. Click **+ New request** and type a building and room, for example `Engineering Annex, Room 999`.
3. Choose Electrical and enter `A projector is not turning on in the classroom.`
4. Submit. Show the new ticket ID and its Submitted status. The six seeded sample requests remain available on the dashboard.

### Step 2: admin views requestA and assigns workerA

1. Sign in as **admin**. The dashboard lists **every** request; the seeded projector request is there.
2. Open the seeded projector request. The admin sees the student's full report.
3. In **Coordinate this repair**, choose `workerA` and click **Assign worker**.

**Show:** status **Assigned**, assigned to Worker A, and a new history entry by Admin.

### Step 3: workerA starts work

1. Sign in as **workerA**. **Your work queue** shows only the seeded projector request.
2. Open it and click **Start work**.

**Show:** status **In Progress**.

### Step 4: studentB opens the seeded sink request

1. Sign in as **studentB**. The dashboard shows studentB's own sample requests, not studentA's.
2. Open the sink request at `Science Hall Room 110`.

### Step 5: admin cannot give requestB to workerA, assigns workerB instead

1. As **admin**, open the seeded sink request.
2. Open the worker dropdown. It reads **`workerA (busy on the seeded projector request)`**.
3. Choose `workerA` anyway and click **Assign worker**.

**Show:** the portal refuses: *"Worker A is already working on the seeded projector request. Choose a worker who is free."* Click **Reload request**. the seeded sink request is still Submitted and Unassigned. The rule is enforced on the server, not just by the label.

4. Choose `workerB` and click **Assign worker**.

**Show:** the seeded sink request is **Assigned** to Worker B.

> A worker counts as busy while they have a request that is Assigned or In Progress. They are free again once that request is Resolved or Cancelled.

### Step 6: nobody can see or touch someone else's request

Do each check in that person's session. Type the URL into the address bar directly. This is what an attacker would try.

| Signed in as | Try | Result |
|---|---|---|
| studentA | dashboard | only the seeded projector request is listed |
| studentA | `http://127.0.0.1:8000/requests/2/` | **"You do not have access to this request or action."** |
| studentB | `http://127.0.0.1:8000/requests/1/` | access denied |
| workerA | dashboard, then `/requests/2/` | only the seeded projector request listed; the seeded sink request denied |
| workerB | dashboard, then `/requests/1/` | only the seeded sink request listed; the seeded projector request denied |

Workers also cannot *modify* the other request. The action buttons never appear for them, and the server rejects a direct form post with the same access-denied page. The automated rehearsal in section 2 checks those direct posts.

### Step 7: workerA marks requestA done

1. As **workerA**, open the seeded projector request.
2. In **Record the fix**, enter `Replaced the projector cable and verified the display works.`
3. Click **Resolve request**.

**Show:** status **Resolved**, with the resolution note and completion time.

Then show that the update is visible to everyone involved:

- **studentA**: open the seeded projector request (refresh if already open). Resolved, the note, and the full history (Submitted, Worker assigned, Work started, Resolved).
- **workerA**: same page, same history.
- **admin**: same page, same history. The dashboard tile **Resolved** now reads 1.

Pages update when you load or refresh them. There are no live pop-up notifications.

### Step 8: studentB cancels requestB

1. As **studentB**, open the seeded sink request. Because work has not started yet, the page offers **Cancel this request**.
2. Click it.

**Show:** status **Cancelled**, and a history entry "Cancelled by requester" by Student B.

Then show that the update is visible to everyone involved:

- **studentB**: the seeded sink request shows **Request cancelled**.
- **workerB**: the seeded sink request is still in their queue, shown as Cancelled, with the same history. There is nothing left to do on it.
- **admin**: the seeded sink request is Cancelled; assign and priority controls are gone. The **Cancelled** tile reads 1.
- studentA and workerA still get access denied for the seeded sink request.

> Students can cancel only their own requests, and only before work starts (Submitted or Assigned). Once a request is Resolved or Cancelled it is read-only for everyone.

## 5. Running the demo again

The seed command never overwrites existing accounts or requests. To restore the six sample requests:

1. Stop the server (`Ctrl+C`).
2. Move `db.sqlite3` out of the project folder (or delete it if you are sure you don't need it).
3. Run `python manage.py migrate` and `python manage.py seed_demo` again. The accounts get the password from your `.env` again.

Don't reset the database during the presentation.

### Jump straight to the end state

To show the finished result without clicking through every step (for screenshots, Q&A, or a backup if the live run goes wrong), run this on a freshly seeded database:

```bash
python manage.py demo_end_state
```

It runs the workflow rules on the seeded projector and sink requests, including the refused workerA assignment. Afterwards the projector request at Library Room 204 is **Resolved** by Worker A and the sink request at Science Hall Room 110 is **Cancelled** by Student B, each with its full history. Sign in as any account to show who can see what.

It runs only when the seeded projector and sink requests are still Submitted. Otherwise it stops without changing anything. To use it after a rehearsal, reset first (steps 1 to 3 above), then run it.

## 6. Troubleshooting

| Problem | Fix |
|---|---|
| `Accounts already exist. Seed skipped` | The database is already seeded. Sign in with the password from `.env`, or reset (section 5) for an empty board. |
| "Invalid username or password" | Usernames are case-sensitive: `studentA`, not `studenta`. |
| "Too many sign-in attempts" | Five failed sign-ins (per username or per computer) lock sign-in for 10 minutes. Wait, or reset (section 5) before the demo. |
| Sent back to the sign-in page mid-demo | Sessions end after 30 minutes without activity. Sign in again. |
| "This request changed. Reload the page" | The page was out of date (someone else changed the request). Click **Reload request** and try again. |
| `That port is already in use` | Another server is running. Stop it, or use `python manage.py runserver 127.0.0.1:8001` and open that address instead. |
| `no such table` errors | Run `python manage.py migrate`. |

This is a classroom prototype. Django's development server is for `localhost` only; don't expose it to a network.

## Final-review additions

Type the building and room in the text field. After assignment, return to the dashboard and
point out “Worker assigned · Administrator”. Combine location with status/category/priority,
then clear filters. Open history to show actor roles and Worker A/Worker B names rather than
numeric IDs. New audit entries preserve the role and assignment name at event time.
Old records from before migration 0003 honestly show “Role not recorded”.
