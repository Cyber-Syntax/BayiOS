# Archived commission period retention and purge

**Status: proposed** (future work — deferred; reminder note)

## Context

O8 made archived commission periods immutable: rate/limit editing and deletion are
blocked once a period is archived. A follow-up question was raised: over years of
use, could accumulated archived commission data bloat the database and degrade
performance?

## Decision (proposed)

Keep archived periods immutable (audit trail; see ADR-0004). Do **not** reintroduce
ad-hoc per-row deletion. If retention is ever needed, add a separate, explicit purge
operation (host/CLI-only) that removes entire archived periods older than a retention
window (e.g. 24–36 months), with safeguards: never touch the active period, and
export/log before deleting.

## Consequences

- Data volume is negligible at the expected scale (~60 periods × a bounded
  rate/limit matrix = tens of thousands of rows). Commission resolution only queries
  the active period via the indexed `period_id` columns, so old rows do not affect
  runtime performance.
- `offers.commission_period_id` is `ON DELETE SET NULL` and offers carry their own
  commission snapshots, so purging periods does not corrupt offers, but it does lose
  the ability to reconstruct historical commission justification.

## Follow-up

Implement the purge operation and choose the retention window only when/if the data
becomes a real concern.
