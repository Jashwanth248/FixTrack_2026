# Final presentation and Q&A notes

## 25-minute talk

| Minutes | Topic and evidence |
|---|---|
| 0–3 | Problem, users and local prototype scope; open /review/ |
| 3–7 | Architecture, folders, permission boundary and database; diagrams below |
| 7–15 | DEMO.md submit → assign → start → resolve; second requester and cancellation |
| 15–19 | Location filters, history roles/names, denied access and stale update examples |
| 19–22 | Test/coverage evidence and migration compatibility; show PR checks |
| 22–25 | AI assistance, remaining human acceptance checks, limitations and lessons |

## Component architecture

```mermaid
flowchart TD
  B[Browser: requester / admin / worker] --> V[Django views and session middleware]
  V --> F[Forms: input validation]
  V --> S[Services: permissions and transitions]
  F --> S
  S --> M[Models and atomic transactions]
  M --> D[(SQLite: users, tickets, history)]
  V --> T[Templates and local CSS]
  T --> B
```

`maintenance/` contains forms, views, services, models, migrations and tests. `templates/`
contains rendered HTML; `static/` contains CSS and the architecture image. `config/` wires
URLs, session/security settings and database configuration. `tools/` contains backup checks
and recovery drills. `docs/` contains design, requirements, test evidence and demo instructions.

## State model

```mermaid
stateDiagram-v2
  [*] --> Submitted
  Submitted --> Assigned: administrator assigns
  Assigned --> InProgress: assigned worker starts
  InProgress --> Resolved: assigned worker adds repair note
  Submitted --> Cancelled: owner cancels
  Assigned --> Cancelled: owner cancels
  Resolved --> [*]
  Cancelled --> [*]
```

## Prepare for 15 minutes of questions

- Why Django and SQLite? One deployable application, built-in auth/CSRF/ORM, minimal local
  setup. SQLite is suitable for this classroom scope; production concurrency needs evaluation.
- Where is authorization? services.py enforces role, ownership and current assignment;
  templates only guide the user. Tests post directly to forbidden actions.
- How are lost updates prevented? A submitted version must match stored version; a stale
  update returns 409. Ticket and history writes share an atomic transaction.
- Is AI a runtime feature? No. Codex assisted implementation and testing. People must
  review generated code and demonstrate understanding. No maintenance report is sent to AI.
- Is everything accepted? Automated functional checks are recorded in VERIFICATION.md.
  The remaining human/NFR checks are listed honestly in TRACEABILITY.md.
- Why store the actor role? It preserves the role used at the time of the event. Old events
  cannot recover roles that were never stored, so they are labeled “Role not recorded”.
- Why a controlled location list? It prevents inconsistent spelling and makes filters reliable.
  The two locations are fictional examples already used by the class demo.

Before presenting: merge the reviewed PR, pull main, back up existing data, migrate, rehearse
with separate browser sessions, and confirm the exact presented commit's CI result. Keep the
demo_end_state command as a fallback on a fresh disposable database. Never reset live in class.
