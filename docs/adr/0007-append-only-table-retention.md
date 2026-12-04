# Retention strategy for append-only tables

**Status: proposed** (future work — deferred; reminder note)

## Context

The append-only tables — `stock_movements`, `reservation_item_events`,
`offer_history`, and `import_batches` — grow per transaction and are the real
long-term growth candidates, unlike commission periods which grow once per month
(see ADR-0006).

## Decision (proposed)

Investigate, in a dedicated effort, a retention/archival strategy for these tables:
- a retention window per table (how long operational/audit history must be kept),
- an archival/export path (e.g. `pg_dump`, a separate archive schema, or file export)
  before pruning,
- host/CLI-only maintenance, never ad-hoc UI deletion.

## Consequences

- No action now: at the current scale these tables are not a performance concern.
- This record keeps the growth visible so it is revisited before it becomes a problem;
  detailed research is still required (row volumes, index coverage, query patterns per
  table, and any legal/audit retention requirements).

## Follow-up

Dedicated research task: measure growth, define retention windows, and design the
archive/prune mechanism.
