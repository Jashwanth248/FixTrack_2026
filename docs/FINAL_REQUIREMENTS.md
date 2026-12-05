# Final classroom implementation baseline

Prepared December 4, 2026 (Pacific). This document records implemented behavior for final
review and supersedes conflicting implementation details in the historical SRS V1 draft.
It does not assert instructor approval or human team sign-off.

## Required behavior

- Existing FR-01–04 authentication/session requirements and FR-10–18 authorization,
  workflow, version conflict and transaction requirements remain in effect.
- FR-05/06: requester reports select exactly `Library Room 204` or `Science Hall Room 110`.
  These are fictional locations already used by the demo, defined once in
  `maintenance/locations.py`. Unknown, blank or whitespace-padded location values return
  HTTP 400 with a field error and no database writes. Description is trimmed, 10–1000
  characters; category must be one of the model choices. Original reports remain immutable.
- FR-07: scoped dashboards show ID, location, category, status, priority, updated time,
  latest action and recorded actor role. Sort by updated time then ID descending; 20 rows
  per page. No history displays “No recorded activity”. Latest-event lookup uses SQL
  subqueries rather than one query per row.
- FR-08/16/25: history shows actor display name, recorded role, UTC timestamp and changes.
  New assignment events store worker ID and display-name snapshots. New events store
  actor role at event time; later role changes do not rewrite earlier roles. Actor names
  are current account display names. History and ticket updates commit atomically.
- FR-09/21: status/category/priority/location filters use AND logic within the authorized
  queryset, survive pagination and reject unknown values with HTTP 400. Location options
  are public fictional reference data, not evidence that any matching ticket exists.
- FR-19: reassignment immediately moves worker access. A worker with an Assigned or
  In Progress ticket cannot take another open job. Current-value updates are no-ops.
- FR-20: owners may cancel Submitted or Assigned requests. Cancellation keeps assigned
  worker read access. Resolved and Cancelled tickets are read-only for everyone.
- FR-22–24: no-op/stale, cross-role visibility and closed-state behavior remain covered
  by the SRS acceptance suite. Pages refresh on navigation; there is no push notification.

## Migration and compatibility

Migration 0003 adds a blank-default actor_role column. It deliberately does not infer past
roles from current accounts. Earlier events display “Role not recorded”; earlier worker
IDs resolve to current display names in one bulk query. Existing free-text locations remain
visible on unfiltered dashboards and details but cannot be selected for new submissions.
The fixed demo list is the only location filter list. No ticket/history is deleted or rewritten.
Back up the database before upgrading; keep the backup outside Git.

## Release evidence and approval

The automated gate requires zero failures, errors, unexpected successes AND expected
failures. The project test runner makes expected failures produce a nonzero exit status.
See VERIFICATION.md for measured results and TRACEABILITY.md for evidence mapping.
Human scope approval, five-person usability, browser/keyboard review, performance/load,
concurrent-writer stress and second-machine restore remain explicitly pending. No approval
or deferral is assumed. Runtime AI, public deployment, SSO, uploads and notifications remain
outside the local demo scope. AI helped development; no model processes user reports.
