# Architecture & Design Document — Aptos P3 Pricing Engine

## 1. Optimization Algorithm: Branch-and-Bound with Bitmask Pruning
Greedy rule selection fails on adversarial carts (e.g., picking a \$10 Buy-2-Get-1-Cap-Free offer instead of 40% off two \$20 shirts = \$16 saving). We model cart pricing as an exact combinatorial optimization problem:
- **Pre-filtering (`CompiledRuleIndex`)**: Active rules are indexed in RAM by `sku`, `category`, and `global_rules`. Only rules matching the cart's SKUs/categories are passed to the solver.
- **Unit Expansion & Bitmasks**: Cart lines are expanded into discrete units (`shirt#1`, `shirt#2`, `cap#1`), each assigned a bit `1 << idx`. Unit-conflict checking is a single bitwise `AND`.
- **Upper-Bound Pruning**: Candidate rules are sorted by max potential saving descending. At any DFS node, if `current_saving + suffix_bound + optimistic_single_unit + optimistic_order <= best_saving` (strictly `<` when tie-breaking), the subtree is pruned.
- **Deterministic Tie-Breaking**: Ties on equal total saving are broken by `(highest_priority_desc, lowest_rule_id_lex_asc)`, guaranteeing identical totals and traces across 1,000+ runs.

## 2. Atomic Rule Versioning & Audit Replay
- Rule sets are stored as immutable `rule_versions` rows in PostgreSQL.
- Publishing updates `active_version_pointer` in a single transaction (with `SELECT ... FOR UPDATE` on PostgreSQL), updates Redis (`active_rule_version`), and broadcasts via Pub/Sub.
- Each replica captures `version_manager._active_index` **once** at the start of `POST /api/v1/quotes` (atomic Python reference swap), ensuring no quote ever mixes rules from two versions.
- `GET /api/v1/quotes/{id}/replay` loads the exact `cart_snapshot`, `customer_context_snapshot`, and `version_id` from the quote audit record (or recent in-memory ring buffer) and re-evaluates deterministically.

## 3. Non-Blocking Hot Path & Durable WAL Audit Persistence
`POST /api/v1/quotes` is an `async def` endpoint using `ORJSONResponse` that executes zero synchronous DB writes on the pricing path:
- **Write-Ahead Log (WAL)**: `QuoteAuditQueue.enqueue()` appends each quote record to a local JSONL WAL file (`quote_audit_wal.jsonl`) and an in-memory recent-quote ring buffer (for immediate replay).
- **Batched Flush & Retry**: A background thread flushes up to 100 quotes every 50 ms in one DB transaction. If the DB is temporarily unavailable, the batch is re-queued at the front of the deque and retried without data loss.
- **Crash Recovery**: On process startup, `recover_wal()` idempotently replays any uncommitted WAL entries (skipping `quote_id`s already in DB) before serving traffic.

## 4. Exact-Sum Discount Spread & Partial Returns
Order-level and multi-unit discounts are spread across lines in integer minor units using the **Largest Remainder (Hamilton) method**, breaking remainder ties toward the **last line** (e.g., 1,000 minor units across 3 equal lines $\rightarrow$ `333, 333, 334`). Partial returns refund `line.net_minor` (e.g., `1000 - 334 = 666`), verified by 500 Hypothesis property-based test cases.

## 5. Concurrency, Idempotency & Failure Recovery
- **Once-per-30-days**: Quoting is read-only. `POST /api/v1/orders/reserve` acquires a per-customer `pg_advisory_xact_lock` (or process lock on SQLite) and checks active `COMMITTED` (last 30 days) or unexpired `RESERVED` claims. Concurrent callers after the first are automatically repriced without the offer (`once_per_30_days_exhausted`).
- **Abandonment**: `RESERVED` claims carry a 15-minute `expires_at` TTL; `POST /cancel` releases claims immediately, and expired reservations stop blocking automatically.
- **Idempotency**: `POST /orders/reserve` supports `Idempotency-Key` with a unique DB constraint to prevent duplicate reservations on client retries.
