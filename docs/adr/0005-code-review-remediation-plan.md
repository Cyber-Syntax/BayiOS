# Code review remediation plan (PR #1)

**Status: accepted**

## Context

PR #1 ("Feat") received 58 automated code-review findings spanning the application
and domain layers, Alembic migrations, templates, scripts and documentation. Every
finding was triaged against the actual code. This ADR records the accepted outcome:
all 58 findings are valid, 54 are accepted for remediation in this PR, and 4
migration data-integrity findings are deferred to a separate data-migration PR
(they are answered and resolved in their review threads).

Source of truth for the triage is the code, consistent with the repo convention
code > `docs/plan.md` > `docs/prd.md`.

## Decision

- 58 findings triaged; **0 false positives**.
- 54 accepted for remediation, grouped below by area and severity.
- 4 deferred (M4–M7): they require a carefully tested, lossy/ambiguous data
  migration over already-applied revisions and are out of scope for this PR.

## Remediation plan

### P0 — Production data-loss guard

- **S1** — `scripts/restore.sh:11`. `TARGET_DB` is overridable via
  `${TARGET_DB:-bayios_restore_check}` and is never checked against the production
  name, so `dropdb --if-exists bayios` can destroy production. *Fix:* reject
  `TARGET_DB == "bayios"` before the first compose command (or remove the override).

### P1 — Products, stock, inventory and reservations

- **R1** — `src/bayios/application/inventory/__init__.py:502`. Count
  completion/reversal read `physical_stock` with the non-locking `get_by_ids` and
  write later; the only guard is an application-level compare (TOCTOU). *Fix:* lock
  product rows (`SELECT ... FOR UPDATE` via a new `get_for_update`) or use an atomic
  compare-and-set for both complete and reversal paths.
- **R2** — `src/bayios/application/ports/products.py:34`. The product port exposes
  no locking read; stock-changing workflows (count, edit, manual adjust, import) read
  products non-locking and can lose updates. *Fix:* add `get_for_update` (and a bulk
  lock) and use it in every stock-changing workflow.
- **R3** — `src/bayios/application/reservations/__init__.py:481`.
  `remove_reservation_item` reads the line with non-locking `get_item` before
  `ensure_removable`, so a concurrent delivery can pass the stale zero-delivered check.
  *Fix:* use `lock_item` before `ensure_removable`.
- **R4** — `src/bayios/application/reservations/__init__.py:490`.
  `change_quantity` never rejects terminal (DELIVERED/CANCELLED) lines, so a terminal
  line can gain open quantity that no downstream flow accepts. *Fix:* raise on
  `is_terminal` before assigning the new quantity.
- **R5** — `src/bayios/application/reservations/__init__.py:548`. Deletion guards
  only on `delivered_quantity > 0`; a full return drives it back to 0 while historical
  stock movements still reference the line, and deletion orphans them. *Fix:* block
  deletion/line removal when any stock movement references the line.
- **R7** — `src/bayios/web/templates/products/detail.html:387`.
  `product.source_url` is rendered verbatim into `href`, so a `javascript:` URL is
  stored XSS. *Fix:* allow-list `http`/`https` at render time and validate the scheme
  on import.
- **R8** — `src/bayios/web/templates/stock/session.html:186`. The save form submits
  only the current page while "Sayımı Kaydet" completes the whole session, so multi-page
  counts silently drop quantities. *Fix:* render all editable lines in the save form or
  persist drafts before pagination.

### P1 — Offers and campaigns

- **O1** — `src/bayios/application/offers/__init__.py:1304`. `update_offer` never
  validates `data.items`; an empty list erases lines or crashes card offers. *Fix:*
  reject empty `data.items` before the transaction, as `create_offer` does.
- **O2** — `src/bayios/application/offers/__init__.py:1765`. `reserve_offer`
  releases the row lock before `create_reservation`, so concurrent clicks can create
  multiple reservations. *Fix:* atomically claim the offer
  (`UPDATE ... WHERE converted_reservation_id IS NULL`) or create the reservation and set
  the link in one transaction.
- **O3** — `src/bayios/application/offers/__init__.py:2275`.
  `final_price or base_price` treats `Decimal(0)` as missing, so a valid zero campaign
  price is saved at the base price. *Fix:* use
  `final_price if final_price is not None else base_price` in `_company_from_benefit` and
  `_line_preview_from_benefit`.
- **O6** — `src/bayios/domain/campaigns/resolution.py:561`.
  `applies_per_unit=False` links without a per-link `discount_type` are missed by flat
  resolution and treated as per-unit via the legacy path. *Fix:* include them in
  `one_time_links` and filter the legacy path by `applies_per_unit is not False`.
- **O7** — `src/bayios/web/templates/offers/form.html:351`.
  `item.campaign_id || 'auto'` converts an explicitly saved no-campaign line into
  `auto`, so an unchanged save can apply a newly active campaign. *Fix:* use
  `item.campaign_id ?? 'auto'` (preserve `''`).
- **O8** — `src/bayios/web/templates/commissions/detail.html:158`.
  `delete_commission_rate`/`delete_commission_limit` have no archived guard and the
  template always renders edit/delete controls. *Fix:* add an archive guard to the delete
  handlers and hide edit/delete controls when the period is archived.

### P1 — Imports and exports

- **I1** — `src/bayios/application/imports/__init__.py:668`. Commit never verifies
  products changed after the preview; concurrent edits are silently overwritten. *Fix:*
  persist a preview snapshot/version and reject stale commits.
- **I2** — `src/bayios/application/imports/offers_json.py:207`. Name-based campaign
  imports pass `CampaignVersion.id` as `campaign_id`, but pricing resolves by parent
  `Campaign.id`; the selection is ignored. *Fix:* map normalized name to the parent
  `Campaign` before building `OfferItemInput`.
- **I3** — `src/bayios/application/imports/offers_json.py:323`. Invalid quantities
  silently become `1`. *Fix:* default only an absent quantity; record a row error for a
  present non-positive/non-numeric value.
- **I5** — `src/bayios/application/campaigns/io.py:84`. Export drops the time
  component of `ends_at`; Excel re-import expires at 00:00 vs JSON's end-of-day. *Fix:*
  preserve the timestamp or normalize date-only ends to end of day in the Excel path.
- **I6** — `src/bayios/application/imports/campaigns.py:556`. Product-only detail
  imports drop category targets and campaign rules because the sheet has no campaign ID.
  *Fix:* use the validated `target_campaign_id` when loading preserved state.
- **I7** — `src/bayios/application/imports/reservations_json.py:307`. A valid status
  contradicting the imported quantities is accepted. *Fix:* validate status against
  delivered/cancelled/open quantities.
- **I8** — `src/bayios/application/imports/reservations_json.py:393`. Unknown
  non-empty `product_id` falls through to name matching. *Fix:* return no match when a
  non-empty ID fails (shared with D6/D7).
- **I9** — `src/bayios/application/imports/campaigns_json.py:166`. "Yeni Kampanya" on
  an ID-matched row enters create with the existing external ID and violates the unique
  constraint. *Fix:* reject that decision for an existing match or strip/remap the
  external ID.
- **I10** — `src/bayios/application/imports/campaigns_json.py:688`. New campaigns skip
  contract validation; a gift without description or percent without value previews
  creatable then aborts. *Fix:* validate the contract for new rows before returning
  `data`.
- **I11** — `src/bayios/application/imports/campaigns_json.py:921`. Malformed payment
  conditions are discarded as warnings, broadening restricted campaigns to all payments.
  *Fix:* record a row error or preserve existing conditions.
- **I12** — `src/bayios/application/imports/reservations.py:126`. Each reservation
  commits before the batch record; a later failure leaves partial imports. *Fix:* one
  transaction, commit once after the batch (shared with D1).

### P1 — Migrations (follow-up revisions)

- **M1** — `alembic/versions/0005_campaigns_and_dealer_pricing.py:49`.
  `current_version_id` validates only the version id, not campaign ownership. *Fix:*
  follow-up migration with `UNIQUE(version.id, campaign_id)` + composite FK; ownership
  check in `set_current_version`.
- **M2** — `alembic/versions/0006_commissions_and_offers.py:568`. ~~Seeds the general
  Chippin limit as a fixed value, but the documented rule is no fixed cap.~~ **Superseded (won't fix):** Chippin
  has no fixed installment limit; limits are operator-configured per period, and when
  no limit row is defined no code-level cap is applied. No migration.
- **M3** — `alembic/versions/0008_chippin_optional_product_group.py:37`. The check
  constraint permits NULL product group for POS/Ödero. *Fix:* follow-up migration
  requiring `(channel='chippin') OR product_group IS NOT NULL`.

### P1 — Deployment and scripts

- **S2** — `.env.example:10` (and `.env.production.example`). Documents a fail-closed
  auth block the app does not implement. *Fix:* remove the auth block until auth is
  implemented.
- **S3** — `.env.production.example:21`. The LAN-only claim is not enforced; the port
  is published on every interface. ~~*Fix: bind the published port to an explicit LAN
  address.*~~ **Superseded (won't fix):** binding a specific host IP breaks Podman-on-
  Windows (the Podman VM has no Windows LAN IP). Enforced instead by the host firewall
  (docs/OPERATIONS.md §4); `BAYIOS_BIND_IP` was reverted.
- **S4** — `compose.yaml:21`. `POSTGRES_PASSWORD` is interpolated verbatim into the
  URI; reserved characters break the connection. *Fix:* require a URL-safe password or
  componentize the DB URL from separate `DB_*` variables.
- **S5** — `compose.yaml:24`. The port mapping has no host IP and binds every
  interface. ~~*Fix: bind to an explicit LAN address (same as S3).*~~ **Superseded
  (won't fix):** same reason as S3; rely on the host firewall.
- **S6** — `scripts/shutdown-bayios.ps1:28`. An unreachable Podman machine is treated
  as a clean stop. *Fix:* surface the condition in `Invoke-BayiosStop` and abort unless
  `-ForceShutdown`.
- **S7** — `scripts/Bayios.Common.psm1:281`. Custom `-ProjectName` never matches the
  fixed `bayios` compose project. *Fix:* propagate `-p` to compose or hardcode `bayios`.
- **S8** — `scripts/update-bayios.ps1:87`. A failed previous-image tag does not disable
  rollback. *Fix:* track tag success and require it in the rollback guard (or abort).
- **S11** — `docs/plans/backup-plan.md:10`. Plans a backup-download link before auth
  exists. *Fix:* remove/condition the link; keep backups CLI/host-only until auth.

### P1 — Documentation and ADRs

- **D1** — `docs/adr/0001-functional-core-transaction-boundaries.md:5`. ADR promises
  atomic imports; offer/reservation imports commit per entity. *Fix:* one shared UoW
  commit (I12) or narrow ADR 0001.
- **D2** — `docs/adr/0004-monthly-commission-periods.md:5`. ADR promises immutable
  commission history; only `archived` is guarded and deletes are unguarded. *Fix:* block
  updates/deletes for non-draft periods (and periods referenced by offers) or revise ADR
  0004.
- **D3** — `docs/scrapper/scrapper.md:36`. Brief maps the scraper id to `products.id`
  (UUID) instead of `external_id`. *Fix:* reword to `external_id`.
- **D4** — `docs/scrapper/scrapper.md:52`. Brief contradicts the implemented name-based
  ID migration. *Fix:* document the migration contract.
- **D5** — `docs/scrapper/scrapper.md:115`. The blank-cell rule omits the Oliz
  blank/zero-clears exception. *Fix:* add the exception.
- **D6** — `docs/scrapper/integration-plan.md:64`. The plan documents ID-only
  no-fallback; JSON importers fall back. *Fix:* enforce no-fallback in JSON importers
  (I8).
- **D7** — `docs/DATA_IMPORT.md:42`. The doc claims no-fallback; JSON importers fall
  back to name. *Fix:* enforce in JSON importers and reconcile doc lines 42/44/121.

### P2

- **S9** — `scripts/vendor_assets.sh:17`. Overwrites `VERSIONS.txt`, deleting the
  flatpickr/font entries. *Fix:* replace only the htmx/alpine lines.
- **S10** — `scripts/backup.sh:52`. Calendar gates skip weekly/monthly copies on missed
  days. *Fix:* period-keyed, existence-guarded copies.
- **S12** — `docs/RELEASE.md:29`. Documents expected head `0020`; head is `0026`.
  *Fix:* change to `0026`.
- **D8** — `docs/DATA_IMPORT.md:109`. "Status read-only" is false for JSON imports.
  *Fix:* scope to Excel/CSV; cross-ref the JSON section.
- **D9** — `docs/plans/campaign-refactor-plan.md:279`. Claims `combines_with_others`
  is enforced; the resolver never reads it. *Fix:* implement + test, or correct the claim.
- **D10** — `docs/plans/offers-improvements-plan.md:129`. Claims a full current-state
  round trip; JSON omits `converted_reservation_id`/commission snapshots. *Fix:* add the
  fields or narrow the claim.
- **O4** — `src/bayios/application/offers/io.py:205`. Export headers
  "Birim Nakit/Kart" aren't recognized by the importer. *Fix:* emit
  "Nakit/Kart Birim Fiyat" with `unit_price_cash`/`unit_price_card` keys.
- **O5** — `src/bayios/application/campaigns/__init__.py:522`. `active_for_basket`
  returns unrelated basket campaigns; the fallback renders all relation labels. *Fix:*
  skip versions without a matching product/category link.
- **O9** — `src/bayios/web/templates/campaigns/form.html:76`. A hidden
  `discount_value` is still submitted. *Fix:* `:disabled` when the type does not accept a
  value.
- **I4** — `src/bayios/application/imports/offers_json.py:514`. Malformed numerics are
  treated as absent. *Fix:* row error for invalid; `None` only for missing.
- **R6** — `src/bayios/application/products/__init__.py:632`. Export is hard-capped at
  10,000 rows. *Fix:* paginate until all rows are fetched.

## Deferred (separate data-migration PR)

These four findings are valid but require a carefully tested data migration over
already-applied revisions (some lossy/ambiguous). They are answered and resolved in
their review threads and tracked separately.

- **M4** — `alembic/versions/0010_merge_duplicate_categories.py:60` (P2). Deleting
  duplicate categories nulls `stock_count_sessions.category_id` (SET NULL); reassign
  session references before deletion.
- **M5** — `alembic/versions/0013_bank_optional_commissions.py:48` (P1). The bank merge
  repoints `bank_id` but not `scope_key`; recompute and resolve collisions.
- **M6** — `alembic/versions/0013_bank_optional_commissions.py:249` (P1). The TV-limit
  conversion broadens bank-specific limits to all banks; preserve bank scope or flag.
- **M7** — `alembic/versions/0014_klima_tier_and_chippin_banks.py:36` (P1). The Klima
  tier collapse picks an arbitrary rate; define a deterministic policy or fail on
  ambiguity.

## Known issues discovered during remediation (follow-up)

- **Pre-existing integration test failure** (not one of the 58 findings):
  `tests/integration/test_reservations_postgres.py::test_delete_cascades_items_events_and_reminders`
  fails. `SqlAlchemyReservationRepository.delete` relies on the DB-level
  `ON DELETE CASCADE`, but the test session uses `expire_on_commit=False`, so
  `session.get(ReservationItem, ...)` returns a stale identity-map object after the
  parent delete. Fix later: either delete items/events/reminders explicitly in the
  repository (ORM cascade) or correct the test/session-expiry contract. Confirmed
  unrelated to the remediation commits via `git log` (no reservation model/repo/migration
  file was touched) and `git stash` rerun.

## Consequences and verification

- Money, stock and concurrency fixes need PostgreSQL integration coverage under
  `tests/integration/`; UI/doc/script fixes need targeted web/unit tests.
- `uv run ruff check src tests` must stay clean; do not run `ruff format`.
- Applied migrations are forward-only: M1/M2/M3 are implemented as new revisions, never
  by editing the cited files.
- Shared fixes: I8/D6/D7 (no-fallback in JSON importers) and I12/D1 (atomic imports) are
  each driven by several findings and should be implemented once.
