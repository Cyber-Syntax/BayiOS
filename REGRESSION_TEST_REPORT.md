# BayiOS Lightweight Regression Test Report

**Date:** 6 December 2026  
**Scope:** Critical alpha workflows and persistence boundaries; no deferred feature requirements.

**New test cases:** 8 (3 workflow/smoke cases and 5 test-database safety cases). The existing campaign persistence test was extended.

## Implemented coverage

- **Product → offer → saved offer:** A PostgreSQL-backed offer retains its product name, regular/website price snapshots, selected cash price, and total after the product is renamed and repriced. The test also retrieves the offer page and checks the dashboard's recent-offer list.
- **Product → campaign:** Extended the existing PostgreSQL campaign round-trip test to verify a product edit does not rewrite the campaign-version product-name snapshot or break the product link.
- **Reservation → stock:** Added a PostgreSQL-backed reservation, delivery, duplicate delivery retry, partial return, and duplicate return retry. It verifies reservation creation is stock-neutral, delivery writes one `delivery_out`, return writes one `return_in`, and final stock and reservation state agree.
- **Navigation smoke:** Added one lightweight web smoke test that requests all eight established main sections and checks the section label and successful response.
- **Test-data safety:** Integration tests reset the target database's `public` schema. Added a preflight requiring `BAYIOS_TEST_DATABASE_URL` to target a database name ending in `_test`, plus five cases for accepted/rejected names. Verified the hook rejects the application database before test collection.

Existing tests continue to cover product edits and stock history, campaign/dealer-pricing persistence, commission constraints, reservation state rules, and dashboard reminders/active-campaign counts. Relevant suites include [test_product_edit_postgres.py](tests/integration/test_product_edit_postgres.py), [test_campaigns_postgres.py](tests/integration/test_campaigns_postgres.py), [test_commissions_postgres.py](tests/integration/test_commissions_postgres.py), [test_reservations_postgres.py](tests/integration/test_reservations_postgres.py), and the web tests for [reservations](tests/web/test_reservations.py) and [campaigns](tests/web/test_campaigns.py).

## Execution and result

- Full suite with a dedicated PostgreSQL database on the dev PostgreSQL server: **689 passed**.
- PostgreSQL integration modules: **28 passed** as part of the full run.
- Full suite without `BAYIOS_TEST_DATABASE_URL`: **661 passed, 28 skipped** (the PostgreSQL integration tests).
- `uv run ruff check src tests`: passed.
- One existing Starlette/httpx `TestClient` deprecation warning remains; no test failures were associated with it.
- The temporary test database was isolated from the application `bayios` database and removed after testing.
- **Post-fix verification:** Full suite with a newly created disposable PostgreSQL `_test` database: **693 passed**; `uv run ruff check src tests`: passed. The disposable database was removed afterward.

## Findings and gaps

- **Confirmed regressions:** The multi-user browser run below reproduced a silent lost update when two users concurrently edit different fields of the same product.
- **Suspected issues:** None from the executed checks.
- Dashboard KPI/reminder behavior is covered by web tests using the existing fake unit of work; only recent-offer dashboard retrieval is also exercised through PostgreSQL.
- Mobile rendering, actual A5 printer output, Windows/Podman LAN isolation, and backup/restore drills are not automated here and remain target-environment release checks.
- Card commission calculations and rounding have existing domain/application coverage; this new suite does not add another card-rate scenario against PostgreSQL.
- No automated browser or load tests were added; the manual browser concurrency run below used three independent contexts. Authentication, WMS/Dynamics integration, and automatic scraping remain outside this alpha scope.

## Recommended next tests

1. Add one database-backed dashboard test for a reservation becoming overdue, if dashboard reminder query behavior changes.
2. Extend PostgreSQL card-offer coverage only when commission resolution or offer persistence changes; keep representative financial values.
3. Keep the `_test` database guard and run the complete suite against a dedicated PostgreSQL test database before alpha releases.

## MULTI-USER CONCURRENCY TEST RESULTS

**Date:** 6 December 2026

**Target:** Browser UI at `http://localhost:8000` and the existing development database.
**Clients:** Three independent Playwright browser contexts (A, B, and C). BayiOS currently has no authentication, so these represent separate browser clients, not authenticated identities.

### Confirmed concurrency bug — fixed and re-tested

**MU-01 — product edit silently lost a concurrent field update (resolved).**

- **Precondition:** Two independent browser contexts opened product `10121`, whose regular price was `39,999.00 TL`.
- **Reproduction:** A changed the product name to `10121 QA-MU-LIVE-EDIT-A`; B changed the regular price to `40,001 TL`. Both submitted concurrently.
- **Expected:** Both field changes are retained, or a stale edit is rejected with a visible conflict so the user can retry.
- **Actual:** Both users received “Ürün bilgileri güncellendi.” B's response showed the original name and `40,001 TL`; A's response showed the renamed product and the original `39,999 TL`. The final database state retained the renamed product but reverted the price to `39,999.00`, silently overwriting B's change.
- **Evidence:** Reproduced through two independent browser contexts on `localhost:8000` and verified in the database. The product name and price were restored; append-only audit history was retained.
- **Likely cause:** Product edits submit a full stale form snapshot. `SELECT ... FOR UPDATE` serializes writes but does not detect that the second form was based on an older version. Additional append-only product price-history rows were retained.
- **Relevant code:** `src/bayios/web/pages/products.py` (`update_product_route`) and `src/bayios/application/products/__init__.py` (`update_product`).
- **Authentication follow-up:** Authentication alone will not resolve this data-loss race. Include stale-form/version conflict handling or safe field-level updates in the auth-era implementation plan.

**Resolution:** The edit form now submits the product's `updated_at` version. After acquiring the product row lock, the application compares that version with the current row and rejects stale submissions with a visible Turkish conflict message before making changes.

**Post-fix verification:** Repeated the concurrent edit using three isolated Playwright browser contexts. Exactly one update succeeded, the stale submission showed the conflict, and the third context refreshed the product view without observing an unintended stock change. The original product name and regular price were restored; append-only audit history was retained.

**Dealer-pricing follow-up:** Review found that the same form also edits a separate `dealer_pricing` row whose timestamp is not reflected in `Product.updated_at`. The form now submits that row's version independently; the application locks and checks it after locking the product, and rejects stale floor-price edits before writing. A missing pricing row uses an explicit sentinel version. PostgreSQL coverage races two dealer-pricing-only edits and verifies one succeeds, one conflicts, and `Product.updated_at` remains unchanged.

Automated coverage includes stale web-form rejection tests and PostgreSQL races for both product-field edits and dealer-pricing-only edits.

### Expected behavior verified

1. **Concurrent product, offer, and reservation workflows:** A edited example product `10121` while B created a draft offer using `12142 A` and C created a reservation using `1000 KMP HA`. All three requests succeeded; the offer and reservation retained the expected product associations and snapshots.
2. **Reservation creation versus stock refresh:** One context created a reservation while another refreshed the stock view. Reservation availability updated without an unintended physical-stock change.
3. **Concurrent delivery and stock refresh:** Two contexts attempted the same delivery while a third refreshed the stock view. One delivery succeeded, the duplicate was rejected, and exactly one outbound movement was recorded. A return restored the stock balance.
4. **Dashboard/module consistency:** Dashboard and module views reflected the concurrent operations; temporary records were cleaned up where append-only history allowed.
5. **Financial and movement integrity:** The saved offer's displayed and stored totals agreed. No duplicate delivery movement or unintended stock deduction was observed.

### Development-data changes and limitations

- **Confirmed concurrency bug:** MU-01 was reproduced before the fix, then passed the post-fix real-browser retest above.
- **Unverified concurrency risks:** Same-field edits, simultaneous imports, and sustained or multi-host load were not tested.
- **Testing limitations:** The browser run covered concurrent product edits and a third user's stock-view refresh; it did not test authenticated-user isolation, which is not implemented.
- The temporary offer and stock-only reservation were removed through the UI. One test reservation remains cancelled because its append-only stock movements prevent safe deletion; its delivery and return movements offset, and the stock was restored.
- The existing example product's name, regular price, and physical stock were restored. Additional append-only price-history entries from the browser runs were retained rather than deleting audit history.
- The existing PostgreSQL integration tests were not run against `bayios`: their fixture drops the target database's `public` schema, and the repository's safety guard intentionally rejects non-`_test` databases.
- This was a targeted localhost concurrency run, not sustained load, multi-host testing, or authenticated-user isolation. Same-field edits and concurrent import commits remain unverified.
