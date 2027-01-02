# Asynchronous application-owned Compose state

Use an application-owned asynchronous storage adapter when reads and transactions return promises. This is a separate JavaScript Compose interface; the existing synchronous `documentSession`, `memorySession`, `sqliteDocumentSession`, and ordinary file-backed session retain their existing behavior.

```js
import { asyncDocumentSession } from '@swirlcreative/janus/compose';

// The application implements these functions; they are not database-driver
// methods provided by Janus.
const storage = {
  read: () => app.readConsistentStateAndJournal(),
  commit: (prior, next) => app.compareAndCommitStateAndJournal(prior, next)
};

const s = await asyncDocumentSession(storage, { create: true });
const owner = s.owner; // persist this independently for reopening
const review = await s.compare('/absolute/path/plan.json');
const evidence = await s.evidence(review.id);
// Inspect evidence, then decide whether to authorize a specific eligible index.
// const receipt = await s.approve(review.id, chosenIndex, 'approval-key');
s.close();

// Reconnect with the independently saved owner, never silently create anew:
// const reopened = await asyncDocumentSession(storage, { owner });
```

All operations other than the synchronous `owner` property and `close()` return promises; await them. Existing policy modules, update callbacks, and archive compatibility predicates remain trusted synchronous functions. The async interface changes how application storage is accessed; it does not add asynchronous policy execution or revise the policy language, evidence identity, approval or reversal semantics.

## Storage contract

* `read()` returns an isolated, consistent `{state, meta, ...identity}` snapshot. `state` is the application's complete cooperating projection, including its nonnegative integer revision; metadata is absent before enrollment and otherwise includes the Janus owner, contract and receipt journal.
* `commit(prior, next)` compares the **exact** prior state, owner, metadata and any storage identity required to detect a stale snapshot. It atomically publishes `next.state` and `next.meta` together in the same application resource transaction. An adapter can map the projection onto normalized application tables instead of storing the business state in a JSON record. It owns that mapping, its validation and concurrency semantics.
* Return `true` only after a confirmed commit. Return `false` only after a confirmed nonpublication, including a stale compare-and-swap. Throw on an unknown outcome; an exception before a commit may conservatively be treated as uncertain too. Do not return a successful write before its receipt journal is committed.
* All cooperating business writers advance revision exactly once; the adapter must also detect changed content even if an ordinary writer omitted the revision increment. Its read and write boundaries must cover all state used by the policies, owner identity, and the journal.

Use one outstanding operation per session. Independently opened sessions still compete through the application's compare-and-swap. A rejected conflicting CAS is never retried automatically. Session close does not close the application's database connection or service; the caller retains that resource.

## Recovering uncertain outcomes

Approval and reversal return the exact receipt produced by the committed transaction, without fetching it over a second storage read. If the commit throws or returns a nonboolean result, the SDK reports an uncertain outcome and quarantines further writes on that session. Read-only state, history, evidence and recovery calls remain available if storage is reachable. Keep the original review ID, index, owner and request key. Reconnect to the same original owner, use `await s.recover(reviewId, 'adopt', approvalKey)` (or `'undo'` with the reversal key), and reconcile an unresolved result before another decision. Never resend a mutation merely to discover its outcome. A subsequent failed read does not erase a previously confirmed receipt.

During enrollment, an uncertain error includes the attempted `error.owner`. This is an identity for checking the original resource, not evidence that enrollment committed. Preserve that identity, inspect the trusted application journal, and reopen if enrollment is confirmed; do not blindly repeat creation.

For independently invoked review UI and worker processes, see the
[durable Compose intent handoff](CLIENTS.md#durable-handoff-for-application-owned-compose-sessions).
Use `await session.inspect(reviewId)` to obtain the owner-bound saved
evidence for display and explicit intent recording. The journal borrows a
separately opened, caller-bound session and never automatically redispatches.

## Verified example and limits

`node qa/compose-async-worker.mjs` uses an actual worker-thread SQLite connection with normalized repair-job and tenant tables, plus an application-owned decision journal. The worker commits the exact projected job schedule and its journal in one SQL transaction. A separate database connection races with decisions, including an edit that omits the revision increment. The native test checks the independent scheduling outcomes, matching memory evidence, stale-state refusal, exact receipts and recovery when the worker exits after SQL COMMIT, reversal, uncertain enrollment, and unchanged other-tenant rows.

This is a generic **adapter contract** and a qualified local SQLite example. It does not include a PostgreSQL, Redis or other database-server driver, authenticate a remote database or policy archive, provide distributed atomicity across independent resources, or reverse external effects. The application's driver and transaction implementation determine consistency, durability, timeouts and identity. Active history is retained within the document metadata and subject to the existing evidence-size limits; explicit review compaction is described below. Use trusted deterministic policy code; this is not a sandbox. The JavaScript interface has strict TypeScript source and installed-package checks. The Python source has a separate awaitable application-owned document adapter; see CLIENTS.md for its exact contract and native qualification.

## Normalized application tables (Node SQLite)

Use `sqliteProjectionStore` when the application already stores its state in multiple normalized tables rather than a JSON body row. It adapts the existing async document session; the application chooses a complete projection, owns its data and maps a changed projection back into its own tables. Janus does not create or migrate the business tables. Create the dedicated journal once as part of your application's own migration:

```sql
CREATE TABLE main.janus_projection_journal (
  resource TEXT PRIMARY KEY NOT NULL,
  body TEXT NOT NULL
) STRICT, WITHOUT ROWID;
```

```js
import { asyncDocumentSession, sqliteProjectionStore } from '@swirlcreative/janus/compose'

// db is your existing idle Node DatabaseSync connection.
const storage = sqliteProjectionStore(db, {
  resource: 'warehouse-west',
  readState(db) {
    const { revision } = db.prepare('SELECT revision FROM warehouses WHERE id=?').get('west')
    const inventory = db.prepare('SELECT sku,available,reserved FROM bins WHERE warehouse=? ORDER BY sku COLLATE BINARY')
      .all('west').map(row => ({ ...row }))
    return { revision, inventory }
  },
  writeState(db, next, prior) {
    // This application permits changing quantities only, not changing SKU identity.
    if (JSON.stringify(next.inventory.map(x => x.sku)) !== JSON.stringify(prior.inventory.map(x => x.sku))) throw new Error('SKUs changed')
    const update = db.prepare('UPDATE bins SET available=?,reserved=? WHERE warehouse=? AND sku=?')
    for (const item of next.inventory) {
      if (update.run(item.available, item.reserved, 'west', item.sku).changes !== 1) throw new Error('missing SKU')
    }
    if (db.prepare('UPDATE warehouses SET revision=? WHERE id=?').run(next.revision, 'west').changes !== 1) throw new Error('missing warehouse')
  }
})
const session = await asyncDocumentSession(storage, { create: true })
// Retain session.owner, compare, explicitly approve, recover or undo just as above.
```

The adapter reads the projected state and exact journal in one SQLite transaction. When publishing, it uses `BEGIN IMMEDIATE` and compares both with the prior snapshot, including projected changes made without a revision bump. A definite conflict returns false without writing. A changed state must advance its revision exactly once; the mapper's resulting projection and journal are checked before commit. The journal and application writes are committed together on the supplied connection, or rolled back together on failure. Read-only comparison does not write business rows. A caller that loses acknowledgement must reopen with its original owner and recover its original key before doing more work.

Use an idle `DatabaseSync` connection and trusted, synchronous mapping callbacks. Do not issue transaction controls, DDL, PRAGMAs, or journal writes in callbacks; do not use other connections, remote APIs or external effects inside the mapper. The caller must include all relevant business data in the stable projection, keep ordering deterministic and provide a nonnegative safe-integer revision. This interface does not verify arbitrary callback side effects, own the connection, or change its durability configuration. The methods return promises for async Compose compatibility, but SQLite reads and writes still block the calling JavaScript thread. An actual nonblocking external store requires its own async adapter and atomic CAS implementation. No distributed transaction or automatic external database support is implied.

Run the native normalized warehouse exercise with `node qa/sqlite-projection.mjs` on Node 24+. It uses a separate database connection, an actual partial row write followed by a rollback, a real process exit after commit, original keyed recovery, and reversal while preserving unrelated rows.

The native Python SDK also provides
[`SQLiteProjectionStore` and `AsyncSQLiteProjectionStore`](CLIENTS.md#normalized-application-tables-python-sqlite)
using the same normalized SQLite journal and state CAS with the existing
Python document provider. The awaitable Python wrapper, like the Node SQLite
adapter, performs blocking local SQLite I/O. Equivalent application callback
contracts share the same provider journal and receipt format; the Python/Node
cross-runtime repair fixture verifies this without a JSON business-state row.

## Existing JSON columns with composite application keys (Node and Python SQLite)

Use `sqliteJSONColumnStore` when an existing application stores its state in a JSON TEXT column selected by one or more typed business keys. Create the ordinary dedicated `janus_projection_journal` table once as part of your own migration, exactly as above. The adapter does not create tables or insert application rows.

```js
import {asyncDocumentSession,sqliteJSONColumnStore} from '@swirlcreative/janus/compose'
const storage=sqliteJSONColumnStore(db,{
  resource:'tenant-west/project-7',
  table:'project_config',
  keys:{tenant_id:'west',project_id:7},
  column:'config_json'
})
const session=await asyncDocumentSession(storage,{create:true})
// Retain session.owner; reopen with the same mapping and original owner.
```

The existing row's JSON object contains a nonnegative safe-integer revision and ordinary Janus-compatible values, with no reserved _janus field. No metadata is embedded in that JSON. The mapping pins the resource, schema definition, column and exact typed key values; declaration order of composite keys is immaterial. Select 1–8 keys, and exactly one existing ordinary main-table row must match with exact SQLite key types. Use a trusted idle DatabaseSync connection and a UTF-8 database; the mapped TEXT column is bounded to 1 MiB before values are decoded, and the normal stricter document limits apply. Malformed UTF-8, JSON, duplicate object keys and unsupported values reject. The mapped table must have no triggers; no writes to other rows or unrelated columns are allowed. Schema definition drift is refused.

Reads pin the complete current logical JSON and its exact raw text in one transaction. Even a whitespace-only competing edit makes the earlier CAS stale. Metadata-only enrollment and review preserve the business bytes; a successful business edit writes the requested JSON value and increments revision exactly once. The changed JSON's formatting may change; reversal restores eligible logical state, not original formatting bytes. The same SQLite transaction publishes the selected JSON and the separate owner/journal. Existing exact CAS, rollback and original-key recovery apply. No external effects, automatic retry, database permission gate or distributed transaction is supplied.

Run `node qa/sqlite-json-column.mjs` with Node 24 for native composite-key application and rollback/recovery controls.

### Reopen the same JSON column from Python

The Python adapter uses the same dedicated journal, mapping fingerprint, exact raw-text CAS, and typed INTEGER/TEXT business keys as the Node adapter. It opens an existing owner and saved Node review; it does not run JavaScript policies, choose an alternative, or enroll a replacement owner.

```python
import sqlite3
from contextlib import closing
from swirlcreative_janus_source.janus_sqlite_json_column import AsyncSQLiteJSONColumnStore
from swirlcreative_janus_source.compose_async_document_client import async_compose_document_client

async def inspect_saved_review(path, original_owner, review_id):
    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        storage = AsyncSQLiteJSONColumnStore(
            db, resource="tenant-west/project-7", table="project_config",
            keys={"tenant_id": "west", "project_id": 7}, column="config_json",
        )
        session = await async_compose_document_client(storage, owner=original_owner)
        try:
            return await session.evidence(review_id)
        finally:
            session.close()
```

When authorized, the existing client supports `approve(review_id, index, request_key)`, `recover(review_id, action, request_key)`, and `undo(review_id, request_key, parent_key)`. For synchronous applications use `SQLiteJSONColumnStore` with `ComposeDocumentClient(storage, owner=original_owner)`. The awaitable adapter still performs blocking `sqlite3` I/O on the caller-owned connection; it does not move work to a background thread. Use an idle trusted SQLite connection, preserve the original owner and mapping, and keep the existing constraints above.

Both runtimes normalize supported JSON numbers using JavaScript-compatible IEEE double parsing for decimal/exponent spellings, then require a finite safe integer; negative zero and unsupported values are refused. This is not arbitrary-precision decimal storage. The initial raw text is compared exactly, and formatting may change only when business JSON is written.

Run `python -B qa/sqlite-json-column-cross.py` for two existing-schema applications using native Node and Python, both directions of confirmed process-loss recovery, typed key rejection, unrelated-row preservation and reversal.

## Coordinate several existing JSON documents (Node and Python SQLite)

A service may already keep routing, access rules and capacity in different JSON TEXT columns. Its revision can be a separate application column or table. Use the new projection instead of adding revision fields to business JSON or writing a custom mapper.

```js
import {asyncDocumentSession, sqliteJSONDocumentProjectionStore} from '@swirlcreative/janus/compose'

// db is your existing idle DatabaseSync connection, with foreign_keys ON.
const keys = {tenant: 'north', service: 7}
const col = (table, column) => ({table, keys, column})
const store = sqliteJSONDocumentProjectionStore(db, {
  resource: 'service-7',
  group: 'change',
  revision: col('service_revisions', 'rev'),
  documents: {
    routing: col('service_configs', 'routing'),
    rules: col('service_configs', 'rules'),
    limit: col('limits', 'policy')
  }
})
const session = await asyncDocumentSession(store, {create: true})
// Review and explicitly approve a plan writing the single logical 'change' group.
```

The application creates its own schema, revision row and existing dedicated `janus_projection_journal` table. Each document is an existing JSON object or array stored as UTF-8 TEXT, using the ordinary portable exact safe-integer domain for numbers. Numeric spellings that round to another value or negative zero are refused before enrollment/read. JSON stored strings, booleans, null and nested objects or arrays are supported. Up to eight documents are bound by explicit typed composite keys, and the mapping fingerprint pins tables, keys and columns. Ordinary main tables only, with no triggers; same-table selectors use the same key-column contract, and duplicate targets are refused.

The projected state is `{revision, change: {routing, rules, limit}}`. A saved comparison writes the named group as one field. The adapter checks exact raw text and all prior selected state/journal data in the SQLite transaction, increments the external revision when required, and writes only changed documents. Several changed columns of the same physical row, including the revision, use one update so normal cross-column constraints see the complete change. Unchanged document bytes and unrelated rows/columns are preserved. Changed documents are canonically serialized; undo restores logical content, not old formatting.

Use `create: true` for enrollment only, then reconnect with the identical mapping and recorded owner. On a possible committed response loss, stop writing and recover the original key before another decision. These are local application-owned transaction guarantees; the adapter neither creates nor synchronizes arbitrary external databases. See the executable tests `qa/sqlite-json-documents.mjs`, `qa/sqlite-json-documents-owner.mjs`, and `qa/sqlite-json-documents-exact-numbers.mjs`.

### Reopen the same JSON document group from Python

The Python source package supports the same mapping and journal. For example, reuse your existing SQLite connection and original owner:

```python
from swirlcreative_janus_source.janus_sqlite_json_documents import (
    AsyncSQLiteJSONDocumentProjectionStore,
)
from swirlcreative_janus_source.compose_async_document_client import (
    async_compose_document_client,
)

keys = {"tenant": "north", "service": 7}
def col(table, column):
    return {"table": table, "keys": keys, "column": column}

store = AsyncSQLiteJSONDocumentProjectionStore(
    db, resource="service-7", group="change",
    revision=col("service_revisions", "rev"),
    documents={
        "routing": col("service_configs", "routing"),
        "rules": col("service_configs", "rules"),
        "limit": col("limits", "policy"),
    },
)
session = await async_compose_document_client(store, owner=original_owner)
```

Use `SQLiteJSONDocumentProjectionStore` with `ComposeDocumentClient` for synchronous use. The Python awaitable wrapper still uses blocking local sqlite3 operations. Both runtimes use the identical typed scope, mapping fingerprint, exact raw JSON identity and journal. Store only mathematically exact safe-integer numbers, nested JSON object or array documents, well-formed text, Boolean and null. Reversal restores logical data, not original formatting of changed documents. Unchanged raw documents remain unchanged in either runtime.

The reciprocal native test `qa/sqlite-json-documents-cross.py` uses the same application file and original owner across actual Node and Python calls, including committed process exit in both directions and original receipt recovery/reversal. The caller must retain the original owner and action key.

## Application storage in another language

`executableDocumentStore` connects Compose to a trusted local application executable without requiring the application to implement JavaScript storage callbacks. The application owns its storage transaction and journal; Janus still evaluates trusted JavaScript policy modules and never chooses or approves a mutation for you.

```js
import {asyncDocumentSession, executableDocumentStore} from '@swirlcreative/janus/compose'
const storage=executableDocumentStore('/absolute/path/to/my-storage-program',['--resource','warehouse-west'])
const session=await asyncDocumentSession(storage,{create:true})
// Save session.owner independently. Reopen with {owner: savedOwner}, not {create:true}.
// Compare trusted policies, inspect evidence, explicitly approve an eligible index.
```

The adapter runs the exact executable and argument array directly (no shell), once for each storage exchange. The executable reads one UTF-8 JSON line to EOF and writes exactly one JSON response line to stdout, then exits successfully. Requests are `{"op":"read","args":[]}` and `{"op":"commit","args":[prior,next]}`. A read returns `{"result":{"state":{...},"meta":{...},...}}`; omit meta before enrollment. Extra snapshot fields can carry opaque CAS identity. Preserve all prior fields when checking the exact state/journal, not just revision. A commit result `{"result":true}` means the requested business state and opaque Janus metadata were durably committed together in one transaction; `{"result":false}` means definitely not published. Exit nonzero, missing/invalid/oversized reply or timeout throws. The SDK stops writes on an uncertain session; reopen with the original owner and recover the original key, never automatically repeat a mutation. Keep the owner and decision intent independently as in the existing recovery guide.

Each request and reply is capped at 8 MiB including newline; stderr is capped at 64 KiB and is not sent back to the caller. The default 5-second deadline covers the process exchange and clean exit; `timeoutMs` can be 1–60000. Linux only, explicit absolute executable path, direct argv, minimal PATH/LANG environment. Use only trusted executable and policy code. This is not arbitrary process capture, remote authentication or a sandbox. Do not detach descendants or let them outlive the exchange. The outer response object must have exactly one literal result member; contradictory duplicate acknowledgements are rejected. The application must implement exact CAS, durability and all relevant projection invariants; no distributed transaction or automatic database driver is implied. One process per exchange trades startup overhead for simple integration.

The included [warehouse storage executable](examples/executable-storage/warehouse.py) uses Python's SQLite library over normalized application tables and a transactionally committed journal. Run `node qa/executable-storage.mjs` from the checkout to exercise independent writer conflict, exact compare evidence, process loss before and after commit, recovery and undo.

## Application storage over HTTP

Use `fetchDocumentStore` when your trusted application already owns an HTTP endpoint that can read its state and atomically compare and publish a projection and journal. Janus does not deploy this endpoint or access a database directly. It uses the same storage contract and evidence/receipt format as the executable and callback adapters.

```js
import {asyncDocumentSession, fetchDocumentStore} from '@swirlcreative/janus/compose'
const storage=fetchDocumentStore('https://application.example/internal/janus-storage',{
  headers:{authorization:`Bearer ${appStorageToken}`}
})
const session=await asyncDocumentSession(storage,{owner:savedOwner})
// Compare trusted policies, inspect evidence and explicitly authorize one choice.
```

The endpoint is a caller-chosen, trusted configuration value, never an arbitrary user-input URL. HTTPS is required except HTTP URLs that parse to 127.0.0.1 or [::1] for local development. No redirects or implicit credentials; explicitly supplied application headers are snapshotted, and request/accept media type is `application/x-ndjson`. Do not put secrets into URLs, policy source or decision metadata. For each exchange Janus sends one POST containing exactly the executable adapter's NDJSON request (`read` or `commit`). Respond HTTP 200 with `Content-Type: application/x-ndjson` and one complete `{"result":...}` line. A commit true means durably published state and journal together; false means definitely not published. Other HTTP statuses, missing/invalid/oversized/contradictory reply or timeout are not confirmed publication. The adapter issues no automatic retry, and cancellation cannot reverse a committed transaction. Reopen with the original owner and recover the exact original key. HTTP status alone is never a receipt. Keep proxies and application middleware from transparently replaying mutations; they also must preserve the exact CAS semantics.

Requests and decoded responses are capped at 8 MiB including the newline. The default five-second deadline includes headers and full body; `timeoutMs` accepts 1–60000. Authentication, access policy, server durability, timeout handling and projection/transaction correctness remain the application's responsibility. This is not a generic URL-fetching service, public server, distributed transaction, remote database driver or security certification. `node qa/fetch-storage.mjs` exercises a real loopback HTTP service with normalized SQLite theatre state, an independent competing writer, durable journal, actual lost response after commit, original recovery and reversal. No external service or HTTPS deployment was exercised by that local test.

## Repeated comparisons and growing journals

On the JavaScript Compose path, the current application view and the latest
saved review for route reuse are read from one isolated storage snapshot.
Comparisons still open a fresh transaction and validate the exact current
view and compare-and-swap of the full state/journal before publishing the
review. No durable review or owner identity is cached, and the existing
canonical evidence, approval, reversal and recovery contracts are unchanged.
With an existing latest review and reuse enabled, a comparison now reads the
store twice (input and fresh publication pair), not four times, whether or not
any prior route can ultimately be reused.
Explicit reuse:false still reads only the current view and the new publication
pair. This removes repeated full snapshot exchanges for executable and HTTP
stores as journals grow; it does not change the full-snapshot wire format
or size limits. The optional archive API below can explicitly retire old
reviews into caller-owned immutable storage. Neither path claims constant-size
exchanges or universal speed.

## Compacting a long-lived review journal

A persistent application owner can accumulate a large journal even when business
state stays small. Use explicit review compaction to move retired reviews into
application-owned immutable archive storage without changing the business
state or its revision. The current owner, original review IDs and receipt keys
remain the same. Compaction is optional; existing sessions do not automatically
archive or delete history.

```ts
import {
  compactComposeReviews, inspectArchivedReview, recoverArchivedReceipt,
  type ComposeReviewArchive
} from '@swirlcreative/janus/compose'

// These are application-owned durable storage operations (not SDK drivers).
const archive: ComposeReviewArchive = {
  put: (pin, chunk) => app.putImmutableReviewChunk(pin, chunk),
  read: pin => app.readReviewChunk(pin)
}

// Reuse the exact document storage adapter and independently saved owner.
const outcome = await compactComposeReviews(storage, archive, {
  owner, retainLatest: 2, maxArchive: 32
})
if (outcome.committed) console.log(outcome.archived)

// Only for a review that has actually been retired.
const saved = await inspectArchivedReview(storage, archive, {
  owner, review: retiredReviewId
})
const receipt = await recoverArchivedReceipt(storage, archive, {
  owner, review: saved.id, action: 'adopt', key: originalApprovalKey
})
```

The synchronous Python equivalent uses the same document storage contract
and an archive object exposing `put(pin, chunk)` and `read(pin)`:

```python
from swirlcreative_janus_source.compose_review_archive import (
    compact_compose_reviews, inspect_archived_review, recover_archived_receipt,
)

outcome = compact_compose_reviews(storage, archive, owner=owner,
                                  retain_latest=2, max_archive=32)
if outcome["committed"]:
    print(outcome["archived"])
saved = inspect_archived_review(storage, archive, owner=owner,
                                review=retired_review_id)
receipt = recover_archived_receipt(storage, archive, owner=owner,
                                   review=saved["id"], action="adopt",
                                   key=original_approval_key)
```

Both implementations keep the latest reviews and any unreversed adoption that
can still be current. Retired records keep their original lineage links even
when retained reviews are interleaved. Archive lookup verifies the content
pins, original owner and complete review lineage; it does not execute saved
policies or authorize an adoption. Recover an already-recorded receipt with
its original action and request key. Active reviews, including the still-current
adoption and its reversal, continue through the ordinary session API. A retired
review cannot be independently approved or reversed through the archive API.

**Storage responsibilities.** Return `true` from `put` only after durable
publication of immutable content under the exact supplied pin. A repeated put
of identical content must be safe; never overwrite different content at that
pin. Read must return the exact JSON content, including all original evidence.
Keep referenced archive chunks private and available for the lifetime of the
journal. The SDK writes and verifies chunks before one exact live-state and
journal CAS. A rejected CAS preserves live history and may leave unreferenced
archive chunks. If the commit outcome is uncertain, `ArchiveCommitUncertain`
carries the original owner and attempted archive head (Python:
`error.owner`, `error.head`). Reopen the original resource and check its
actual journal head before another compaction. Do not retry blindly or delete
chunks based only on an error. This is an application-owned durability contract,
not a distributed transaction, backup service or automatic retention policy.

**Bounds.** Retain 1–32 latest reviews (default 2); archive up to 64 eligible
reviews per call (default 64). Each immutable chunk is bounded to 1 MiB
canonical encoded JSON, with a default 256-chunk traversal limit (configurable
up to 4,096). Lookup checks the full bounded archive and active lineage, so
archive traversal is not constant-time. Compact from the original authorized
storage adapter before the full-snapshot wire reaches its 8 MiB frame limit.
If already over that limit, maintenance requires a direct adapter that can read
and commit the actual existing journal. Ordinary older session clients see only
active history after compaction; use the archive-aware API for retired IDs.

**Verified example.** In a local SQLite work-order example with 360 jobs and
three alternatives per review, 20 saved comparisons made the ordinary portable
read exceed the 8 MiB frame limit. In a separate continuation with more than 20
reviews, explicit compaction reduced the live journal from 4,704,266 to
673,007 bytes; the actual portable read returned a 1,503,474-byte frame.
The test retained current undo, preserved original links and exact recovered
receipts, rejected stale CAS and damaged archive contents, and reopened the
same SQLite journal through both Python and Node. These are measured data
sizes for this workload, not a general runtime or storage-compression claim:
the full historical evidence still occupies application archive storage.

Run `python3 -BS qa/compose-review-archive.py` (requires Node for the
same-file peer checks). The JavaScript declarations cover the archive
callbacks, typed state receipts, bounds, and uncertain publication error.


## Awaitable saved-decision consumers in Python

For Python services that consume existing Node Compose decisions without evaluating policies, use [the awaitable Python saved-decision client](CROSS-JSON-DECISIONS.md#awaitable-python-decision-consumers). It reuses the same application-owned awaitable storage contract, stages the evidence and explicit decision in one snapshot, and preserves original-owner and original-key recovery after uncertain or cancelled writes.

## Python storage producers

Use the installed Python helper to implement the application side of the existing executable or HTTP storage wire. The application retains the database, projection rules and atomic state+journal CAS:

```python
from swirlcreative_janus_source.janus_storage_handler import serve_executable_storage

serve_executable_storage(read=store.read, commit=store.commit)
```

The executable helper reads exactly one bounded UTF-8 LF request and EOF, then calls a trusted synchronous read or commit callback. For HTTP, enforce authentication and authorization and the 8 MiB byte limit while reading the request, then pass the bounded body to `handle_storage_frame(body, read=..., commit=...)`. Return status 200 with `application/x-ndjson` only when the helper succeeds. The helper rejects duplicate JSON keys, malformed framing and snapshots, nonfinite values, unsafe integer representations (including integer-valued floats), and nonboolean CAS replies. Store opaque identities that require a wider exact representation as strings.

The helper does not serve HTTP, authenticate the client, own transactions, enforce a process deadline, or retry a mutation. A callback failure or incomplete acknowledgement is not a definite negative commit result: publish no success acknowledgement, reopen the original owner and recover the original request key before another mutation. The executable transport supplies its own deadline. Callbacks are synchronous; the application chooses how to integrate them with an async server.

The [warehouse example](examples/executable-storage/warehouse.py) now uses this helper with a real normalized SQLite transaction. Run `python3 -BS qa/storage-handler.py` for strict frame and acknowledgement controls and `node qa/executable-storage.mjs` for the actual separate-process storage and recovery path.

## Node storage producers

A Node application can implement the same executable or already-bounded HTTP
wire without hand-written NDJSON framing. Use the installed Compose exports:

```js
import { serveExecutableStorage } from '@swirlcreative/janus/compose'

// Your application-owned callbacks can return promises. They own the
// consistent projection and atomic state+journal compare-and-swap.
await serveExecutableStorage({
  read: () => store.read(),
  commit: (prior, next) => store.commit(prior, next)
})
```

For an HTTP integration, authenticate and authorize in your application and
enforce the exported `STORAGE_LIMIT` (8 MiB including LF) during request
reading. Pass the bounded `Uint8Array`/Buffer to
`await handleStorageFrame(body, {read, commit})` and return HTTP 200 with
`Content-Type: application/x-ndjson` and the resulting bytes only on success.
The helper does not serve HTTP, authorize access, own transactions or retry.
Both helpers await trusted sync or async storage callbacks. The stream helper
waits for a complete bounded request **and EOF** before calling either
callback, then waits for the Node Writable completion callback; write
backpressure is not a short-write result.

The producer rejects malformed UTF-8 or framing, duplicate JSON keys at any
nesting (including escaped-equivalent keys), malformed snapshots, invalid
Unicode, nonfinite or unsafe integer-valued numbers, negative zero, and
non-JSON output. For portable JSON numbers use finite IEEE-754 numbers,
safe integers for integer-valued numbers, and unsigned zero. JavaScript
JSON serialization cannot preserve negative zero; the Node producer
rejects it, including negative underflow parsed as negative zero, both
on input and callback output. The existing Python producer is unchanged
and may serialize negative zero, so do not use it for cross-language
opaque numeric identities. Sign-sensitive or wider exact identities
must be strings. Omit `meta` on an unenrolled
read rather than serializing JavaScript `undefined` (the in-process
`sqliteProjectionStore` returns an optional undefined `meta`; an application's
wire read callback can explicitly omit that optional field). Preserve all
other opaque fields through CAS. A commit callback must return exactly
`true` after confirmed durable publication, or `false` after confirmed
nonpublication. A thrown/rejected callback, incomplete write or lost response
is an uncertain outcome to the client, never a synthesized negative ACK.
Return an HTTP error or let the executable fail, then use original-owner and
original-key recovery before another mutation. The caller/transport owns its
deadline; the helper neither cancels application I/O nor provides a sandbox.

The [Node warehouse example](examples/executable-storage/warehouse.mjs) uses
the same normalized SQLite rows and journal as the Python executable example.
Run `node qa/storage-handler.mjs` for strict frames and actual Writable
completion/failure controls and `node qa/node-storage-producer.mjs` for the
native executable/HTTP transaction, lost response and same-database
Node/Python recovery evidence. The HTTP fixture is local loopback only, not
an authenticated production server.

## Portal storage producers

Portal applications can use the same storage wire with the native
`sdk/janus_storage_handler.portal` source module. It uses the ordinary
Portal JSON-document and stdin APIs, with no native shim or registry
dependency. The app explicitly dispatches a decoded request to its own
read or atomic CAS implementation; the SDK does not choose policies,
own the database transaction, authenticate HTTP or retry.

```portal
use "janus_storage_handler.portal" as storage;

fn run()->result<str>{
 let request:storage::StorageRequest=storage::read_request()?;
 if eq(request.op,"read"){
  return storage::read_reply(app_snapshot_json()?);
 }
 let published:bool=app_compare_and_swap(request.prior,request.next)?;
 return ok<str>(storage::commit_reply(published));
}
```

The application supplies the two app functions and prints the returned
frame followed by `flush()` only on success; any unconfirmed outcome
must exit unsuccessfully, not emit a negative ACK. For already bounded
authenticated HTTP bodies, use `decode_request(frame)` instead.
`read_request()` waits for EOF and validates all input before dispatch.
The same 8 MiB frame cap applies to input and encoded replies, subject
also to Portal's bounded JSON-document depth/node limits.
The returned snapshots preserve all fields, including opaque CAS identity;
their JSON formatting is not an identity guarantee. The module rejects
malformed UTF-8, duplicate decoded keys, unpaired surrogate escapes,
nonfinite and unsafe integer-valued numbers, and negative zero, including
negative underflow. Use strings for wider or sign-sensitive identities.

Use `storage_limit()` to bound request reading for HTTP. The caller owns the
transport deadline, authentication, state/journal atomicity, and process
lifetime. `commit_reply(true)` requires definite durable publication,
`commit_reply(false)` requires definite nonpublication. A failed callback,
partial output or lost reply remains uncertain: reattach to the original
owner and recover the original request key before another mutation.

The [Portal warehouse](examples/executable-storage/warehouse.portal)
uses the exact normalized SQLite tables as the Python and Node warehouse
examples. With the existing Portal RC39 Linux compiler and Node 24:

```sh
P=/absolute/path/to/portal
"$P" compiler --edition graph-v1 build examples/executable-storage/warehouse.portal --source-root "$PWD" -o /tmp/janus-warehouse
node qa/portal-storage-producer.mjs /tmp/janus-warehouse
"$P" compiler --edition graph-v1 build qa/portal-storage-frame.portal --source-root "$PWD" -o /tmp/janus-frame
python3 -BS qa/portal-storage-handler.py /tmp/janus-frame
python3 -BS qa/portal-storage-package.py "$P"
```

Native qualification covers deliberate nonwinning adoption, competing
writer stale refusal, partial transaction rollback, a successful COMMIT
followed by lost or partial output, original owner/key recovery and explicit
reversal through the existing Python/Node producers on the same database.
The Portal module is included in source npm and wheel packages; it is not
a compiled binary or registry release. No automatic adoption or remote
storage service is provided.

## C++ storage producers

C++17 applications can include [native/storage_handler.hpp](native/storage_handler.hpp)
directly from the source checkout. The header reuses Janus's bounded
`janus::Json` value type; no Janus shared library, database or extra package
is required by the producer. Supply a read callback returning a snapshot
as `janus::Json` and a commit callback returning exactly `bool`.

```cpp
#include "storage_handler.hpp"
#include <iostream>

// Application-owned implementations:
janus::Json app_snapshot();
bool app_compare_and_swap(const janus::Json& prior, const janus::Json& next);

int main() {
  try {
    janus::serve_executable_storage(std::cin, std::cout,
      app_snapshot, app_compare_and_swap);
    return 0;
  } catch (...) {
    return 1; // No successful acknowledgement for an uncertain outcome.
  }
}
```

For an already bounded, authenticated HTTP request, use
`janus::handle_storage_frame(frame, read, commit)` to return the reply.
The application remains responsible for authentication, deadlines,
atomic publication of state and journal, and its entire storage policy.
Return true only after definite durable publication and false only after
definite nonpublication. On a failed or uncertain commit, let the callback
throw rather than returning false. A lost or partial reply remains
uncertain; recover the original owner and request key before mutating again.

This native JSON interface uses the integer-only value domain of
`janus::Json`: signed safe integers through ±9,007,199,254,740,991, strings,
booleans, null, arrays and objects. Decimal and exponent syntax, numeric
negative zero, duplicate decoded keys, invalid UTF-8, unpaired surrogate
escapes and nesting beyond 64 are rejected. The depth limit applies to
the whole frame. Use strings for wider or sign-sensitive identifiers.
Each UTF-8 LF-delimited request/reply is capped at 8 MiB; an executable
request is read to EOF before dispatch.

The [native dispatch application](examples/executable-storage/dispatch.cpp)
uses an ordinary local JSON document, a dedicated stable lock file for
cooperating processes, and same-directory temporary write, file sync,
rename and directory sync to publish the app state and journal together.
It preserves a separate unrelated resource. This is a POSIX local example
for a trusted dedicated directory and cooperating writers, not a remote
or distributed store or a guarantee against noncooperating writers.

Run the native example's independent application and frame controls:

```sh
OUT=$(mktemp -d)
g++ -std=c++17 -O2 -I native examples/executable-storage/dispatch.cpp -o "$OUT/dispatch"
node qa/cpp-storage-producer.mjs "$OUT/dispatch"
g++ -std=c++17 -O2 -I native qa/storage-handler.cpp -o "$OUT/storage-handler"
"$OUT/storage-handler"
```

The application tests deliberate nonwinning adoption, exact whole-snapshot
stale refusal with an independent native writer, process exit before
publication and after durable publication with no reply, original owner/key
recovery, undo and preservation of the other resource. The frame tests
exercise malformed input, invalid result snapshots, callback exceptions
and output failures. This is source-header usage from the checkout; it is
not a compiled binary or public package-registry release.

## Declarative fixed-membership tables (Node SQLite)

For an application with ordinary normalized tables and a stable primary key for each row, use sqliteTableProjectionStore instead of implementing your own read/write mapper:

```js
import {asyncDocumentSession,sqliteTableProjectionStore} from '@swirlcreative/janus/compose'
const storage=sqliteTableProjectionStore(db,{
  resource:'warehouse-west',
  revision:{table:'warehouses',keyColumn:'id',key:'west',column:'revision'},
  collections:{
    inventory:{table:'bins',scopeColumn:'warehouse',scopeValue:'west',keyColumn:'sku',
      fields:['sku','available','reserved'],writable:['reserved']}
  }
})
const session=await asyncDocumentSession(storage,{create:true})
```

Create the same dedicated journal table using the application's migration shown above. The helper does not create business tables. It uses the existing projection adapter, exact CAS and complete post-write readback. By default, each collection is one ordinary main-schema table distinct from the revision table and other collections. Use the explicit partitioned-table option below for disjoint scopes in one table. Select all policy-relevant fields; immutable context collections can use an empty writable list. The key and scope are exact text or safe-integer values. Projected rows contain safe integers, well-formed text or null, not floats, blobs or Boolean coercions. Keys must be unique and stable within the scope; projected rows are sorted by key with binary collation. The complete projection remains subject to existing journal/evidence budgets. No joins, row creation/deletion, key changes, row reordering or writable-scope changes. Only changed rows and the revision row are written; trigger/cascade additional row mutations are rejected and the transaction rolls back. The application remains responsible for all relevant projected fields, schema and resource identity, ordinary data invariants, database durability and cooperating writes. Use the callback adapter for more complex mappings. These are trusted schema declarations, not an arbitrary user SQL facility.

Run node qa/sqlite-table-projection.mjs on Node 24+. Actual tests compare a warehouse policy with memory evidence, choose an explicit nonwinner, verify changed-row count, stale same-revision refusal, keyed reversal and trigger rollback. A separate normalized service dispatch app verifies immutable context and scope isolation. The in-memory database demonstrates SQLite transactional behavior, not power-loss durability.

The explicit resource label names one journal row. At enrollment, the helper atomically stores a versioned SHA-256 fingerprint of the complete declarative mapping in that row's metadata. Reuse the same resource label and mapping to reopen or recover. A different revision key, table, typed scope value, projected or writable columns, or collection execution order cannot reopen or newly enroll over that journal, even if both projections have identical current values. Equivalent field/writable declaration order is normalized. The fingerprint detects accidental mapping substitution; it is not authentication, a database identity proof, or protection against an application deliberately rewriting its own journal. Existing unbound callback-adapter journals are not automatically migrated; use their original adapter or a separate deliberate application migration. Do not ignore a mapping identity refusal or recreate its journal.

Each snapshot also carries a read-only mapping fingerprint, including before enrollment. Pass the complete original snapshot back unchanged as the prior value. A snapshot from another mapping cannot be used for a direct commit even when no journal exists yet.

#### Partition scopes in an existing table

A normalized application can keep multiple scoped collections in one physical table. Opt in with `partitionedTables: ['inventory']` and define at least two distinct typed scopes on that table. Each collection must use the same scope column, primary-key column, complete fields and writable-field set. For example, an existing table can use `PRIMARY KEY(site, sku)` in a complete `STRICT, WITHOUT ROWID` definition, with `west` and `east` as two selected site values.

```js
const scope = site => ({
  table: 'inventory', scopeColumn: 'site', scopeValue: site,
  keyColumn: 'sku', fields: ['sku', 'qty', 'kind'], writable: ['qty']
})
const store = sqliteTableProjectionStore(db, {
  resource: 'stock-transfer',
  revision: { table: 'revisions', keyColumn: 'id', key: 'transfer', column: 'rev' },
  collections: { west: scope('west'), east: scope('east') },
  groups: { transfer: ['west', 'east'] },
  partitionedTables: ['inventory']
})
```

The grouped state can be reviewed, applied and reversed in one existing SQLite transaction; the other scopes remain outside it. Scope and key comparisons use BINARY semantics. A compatible primary-key/index can support indexed lookup; other collations or key order may require a scan. Enable foreign keys and use fixed membership, no main/temp triggers, views, owned-membership or revision-table overlap. Schema and mapping fingerprints are verified. An enrollment collision on a differently collated journal resource aborts rather than replacing a prior journal. Existing one-table defaults and fingerprints are unchanged. See `qa/sqlite-partitioned-cross.py` for a local cross-runtime lost-confirmation and reversal test. This is a single-database projection, not a cross-database transaction.

The same declarative fixed-membership mapping is available in the
[Python SQLite SDK](CLIENTS.md#declarative-normalized-table-projection-python-sqlite).
Use matching resource and configuration identity and portable SQLite INTEGER,
TEXT and NULL fields when sharing a journal. SQLite REAL 12.0 can appear as
Number 12 in Node, but Python rejects REAL even when integral. Use actual
INTEGER storage for portability. The Python saved-decision client
does not execute JavaScript policy code.

## Application executable storage consumers in Python

A Python service can use the existing executable storage wire without
hand-written process and framing logic:

```python
from swirlcreative_janus_source.janus_executable_store import ExecutableDocumentStore
from swirlcreative_janus_source.compose_async_document_client import async_compose_document_client

storage = ExecutableDocumentStore(
    "/absolute/path/to/application",
    ["--resource", "clinic-north"],
    timeout_ms=5000,
)
session = await async_compose_document_client(storage, owner=original_owner)
# Inspect and choose a saved eligible Node Compose decision explicitly.
# Recover with its original review, action and request key after uncertainty.
```

Use the same adapter with `async_document_provider` for native Python
application policy callbacks. Python's saved Compose consumer does not
execute JavaScript policies. The application process owns all business
state, transaction boundaries, journal and durable compare-and-swap.
Preserve the complete prior snapshot, including opaque identity fields.

The helper launches a trusted absolute executable directly, no shell,
once per exchange. It sends one bounded UTF-8 JSON line and EOF, drains
stdout and stderr concurrently, checks clean direct-child exit, and
accepts exactly one literal `result` response member. A CAS response must
be a JSON boolean. Contradictory duplicate keys, malformed UTF-8/framing,
nonfinite or unsafe numbers and negative zero identities are rejected.
Sign-sensitive or larger identities should be strings. Requests and
responses are capped at 8 MiB including LF; stderr at 64 KiB, without
returning its contents. The deadline is 1–60,000 ms, default 5,000. The
async wrapper uses the Python executor for nonblocking pipe supervision;
OS startup, executor scheduling and final process cleanup can extend wall
time. An expired queued request does not start a child. On timeout or
cancellation the worker terminates and reaps the direct child/process group.
Trusted children must not detach descendants. This is not a sandbox or
arbitrary process execution service.

No automatic replay or retry is performed. A committed mutation followed by
exit, missing or partial response, timeout or cancellation is not a
definite negative CAS result. The existing provider quarantines uncertain
writes; retain the original owner and request key and recover before another
mutation.

Run `python3 -BS qa/python-executable-storage.py` with Python 3.12 and Node
24 for the normalized clinic appointment example. It exercises real
separate processes, explicit saved nonwinner, stale/CAS rejection, rollback,
committed lost/partial/cancelled acknowledgement, original recovery and
undo, and actual deadline/cancellation child cleanup.

## Application HTTP storage consumers in Python

The awaitable Python SDK can connect directly to the same explicitly
configured application storage endpoint as Node:

```python
from swirlcreative_janus_source.janus_http_store import HttpDocumentStore
from swirlcreative_janus_source.compose_async_document_client import async_compose_document_client

storage = HttpDocumentStore(
    "https://application.example/internal/janus-storage",
    headers={"authorization": f"Bearer {app_storage_token}"},
    timeout_ms=5000,
)
session = await async_compose_document_client(storage, owner=original_owner)
# Inspect and choose an existing saved eligible decision; recover with original key after uncertainty.
```

Use the same adapter with the ordinary awaitable Python document provider.
The saved-decision client does not execute the original JavaScript policy.
The endpoint owns its transaction, state/journal CAS and authentication.

The adapter uses direct HTTP/1.1 POST, verified HTTPS with the Python system
trust store, or literal loopback HTTP only. For a trusted private CA use an
explicit absolute `ca_file` path; host/certificate verification remains
enabled. Use an ASCII URL with any necessary percent encoding, no URL
credentials or fragment. Explicit headers are snapshotted; transport framing
and media type are owned by the adapter. No redirect, proxy discovery,
implicit credentials, decompression or retry. The response must be HTTP 200,
`application/x-ndjson`, with exactly one complete bounded result frame.
Fixed-length and plain chunked responses are supported. Chunk sizes must
be ASCII hexadecimal with exact CRLF after the size, after each data
chunk and the final zero chunk. Chunk extensions and trailers are not
supported. Conflicting/incomplete HTTP framing, malformed UTF-8, duplicate keys,
unsafe/nonfinite numbers and sign-sensitive negative zero are refused.
Use strings for sign-sensitive or wider opaque identities. Requests and
identity-encoded response bodies are capped at 8 MiB including LF. An HTTP
status alone is never a receipt; commit acknowledgement must be a boolean.

The 1–60,000 ms deadline (default five seconds) covers the exchange, including
headers and body. A worker supervises the direct socket, which is shut down
on deadline or cancellation. System DNS resolution, executor scheduling
and final cleanup can outlive that wait; an expired queued or resolving
request does not issue a subsequent POST. Cancellation cannot reverse a
committed server transaction. On ambiguous mutation, the existing provider
quarantines writes; retain original owner/review/action/key and recover
before sending another mutation. Never enable intermediary automatic POST
retries. This is a trusted application endpoint adapter, not a generic
URL fetcher, public service, authentication system or distributed transaction.

Run `python3 -BS qa/python-http-storage.py` for the local normalized workshop
booking fixture, a real independent Node comparison and Python saved
decision client, lost/cancelled postcommit response recovery, TLS trust/host
refusal and slow or truncated HTTP response controls. No external HTTPS
deployment is exercised.

### Awaitable application-owned Python storage producer

Python applications can expose the existing storage wire from an asynchronous endpoint without blocking an async database driver. Use the same application-owned read and atomic CAS callbacks as the awaitable document provider:

```python
from swirlcreative_janus_source.janus_storage_handler import async_handle_storage_frame

async def handle_body(body: bytes) -> bytes:
    return await async_handle_storage_frame(
        body, read=application_cas.read, commit=application_cas.commit
    )
```

Pass exactly one complete, already bounded storage request body (8 MiB maximum); return the resulting bytes unchanged on success. The application endpoint owns authentication, authorization, request framing, streaming/body limits, deadlines and HTTP status handling. Both callbacks must be awaitable. Read returns the existing snapshot including any opaque wire-safe CAS prior; commit receives that original snapshot and proposed replacement and returns exactly `True` or `False`. A failure or cancellation after dispatch is not a negative CAS acknowledgement: do not retry mutations automatically. Reopen against the original owner and recover the original request key. The helper does not open sockets, begin transactions, shield cancellation, introduce a retry or change the synchronous producer. The existing Node executable/HTTP wire and Python HTTP consumer need no changes.

## Browser-owned IndexedDB documents

Browser applications can use their existing IndexedDB connection as the
owner of one JSON-compatible document and decision journal. Use the
browser-safe source export with an existing, already opened database and
store. It does not include the Node policy evaluator or open a network
connection.

```js
import {
  indexedDBDocumentStore, handleStorageFrame
} from '@swirlcreative/janus/browser-storage'

const storage = indexedDBDocumentStore(existingDatabase, {
  store: 'workshops',
  key: 'workshop-1'
})

// Called only by your own authenticated, authorized application channel.
// body is one complete bounded Uint8Array request.
async function onStorageRequest(body) {
  return await handleStorageFrame(body, storage)
}
```

The application supplies the request/reply transport, request framing,
origin checks, authentication, authorization and deadlines. Do not expose
this handler directly to arbitrary pages or untrusted messages. The
storage wire is the same bounded NDJSON request/reply used by the existing
Node and Python clients. The browser helper returns a `Uint8Array`; the
existing Node producer continues to return a `Buffer`. A trusted Node
Compose client can use an application-owned async read/commit adapter
that sends requests through your channel. Policies still execute in the
trusted Node evaluator, not the browser storage producer.

An existing flat record contains its application's `revision` and other
ordinary JSON fields. Enrollment adds the reserved `_janus` journal
field to that exact record. Use an existing out-of-line key or one
simple property keyPath, with a nonempty well-formed string or safe
integer key. Compound/nested key paths, missing records, reserved
`revision`/`_janus` key paths and key changes are refused. The adapter
does not create databases, stores or records, request permissions, or
close the caller's connection. Non-JSON structured-clone values (such
as dates, blobs, binary arrays and cyclic data) are outside the supported
document boundary; Compose additionally requires its ordinary
integer-safe state and metric subset.

One native readonly transaction captures the isolated record. Commit
opens one readwrite transaction on the same store, checks the exact
canonical document and journal against the prior snapshot, and writes
the new state and journal together only if they still match. It
requests strict durability and confirms success only after the put request succeeds and the native
transaction completes. A request error explicitly aborts the transaction,
even if an application error listener cancels the default abort. A mismatch returns false without a
write. A transaction failure rejects rather than inventing a negative
acknowledgement. The app's other cooperating writers must preserve the
journal and respect the revision protocol. The comparison includes
same-revision state drift. There is no automatic retry, multi-record
transaction coordinator, browser encryption, authentication service or
power-loss guarantee. Browser-origin/profile storage and eviction
remain application concerns.

Keep the original owner and request key before an explicit approval.
If a reply is lost after the browser transaction, the asynchronous
client quarantines writes; reopen the same authorized database and
owner, inspect or recover the original receipt, and reverse only with
the normal explicit keyed undo.

Actual local proof:
`node qa/browser-storage.mjs /absolute/installed/playwright /absolute/chromium`.
The test runs a real Chromium offline-workshop application in two
same-origin tabs, an independent Node scoring oracle, an interleaving
same-revision writer, a deliberate nonwinning adoption and injected lost
reply after native committed write. It closes and reopens the persistent
browser profile, recovers the exact receipt and reverses it, preserving
unrelated app state and an unrelated record. Both simple inline and
out-of-line keys are exercised. A unique-index put failure with an
application error listener canceling the default abort is explicitly
rejected and leaves the record unchanged. The existing Node strict-wire test
`node qa/storage-handler.mjs` remains unchanged. The offline installed
npm package and TypeScript DOM qualification is
`python3 -BS qa/browser-storage-package.py PLAYWRIGHT_PATH CHROMIUM_PATH TSC_PATH`
using the already installed tools.

## Existing JSON files in a Git-backed application

For an application that already stores versioned configuration in a Git
tree, use the existing file projection instead of migrating its state to a
two-file repository. Choose a dedicated trusted local **bare** repository
with an existing direct application branch. Map existing ordinary JSON
files and a revision file containing a nonnegative safe JSON integer.
The adapter stores the original owner and decision journal in a separate
file on the same branch.

```js
import {
  gitTreeProjectionStore, asyncGroupedDocumentStore, asyncDocumentSession
} from '@swirlcreative/janus/compose'

const files = await gitTreeProjectionStore('/absolute/app-config.git', {
  ref: 'refs/heads/app-config',
  revision: 'config/revision.json',
  files: {
    routes: 'config/routes.json',
    allocations: 'config/allocations.json',
    capacity: 'config/capacity.json'
  },
  journal: '.janus/reviews.json'
})
const storage = asyncGroupedDocumentStore(files, {
  group: 'dispatch', fields: ['routes', 'allocations']
})
const session = await asyncDocumentSession(storage, {create: true})
// Save session.owner. Compare a trusted data-only or source plan with
// write: 'dispatch', scoring against the unchanged capacity field.
// Explicitly choose an eligible result; record its request key before approve.
```

The three files and revision must already exist. Each mapped path must
be an ordinary nonexecutable JSON blob, not a symlink, directory or
submodule; the journal path is dedicated and may be newly created.
Map 1–32 distinct fields using normalized relative ASCII paths; the
reserved revision field and journal are separate. Pretty JSON is
accepted, including whitespace before a colon; duplicate keys, malformed
UTF-8 and unsupported JSON values are refused. A mapped file whose
logical value is unchanged retains its original bytes and object ID.
A changed file is written in canonical JSON. The application retains
ownership of the selection and the actual branch. Grouping is optional
and uses the existing grouped-document adapter when related files must
change together. All mapped fields remain visible to the trusted score;
they are not an authorization or field-level permission system.

The adapter reads one immutable commit, maps its selected blobs and
journal, and constructs a replacement Git tree using native Git objects.
Unrelated entries, including directories, ordinary files, executable
modes, symlinks and gitlinks, retain their original object identities.
The same commit contains the changed application files, revision and
decision journal. The exact prior-to-new direct-ref compare-and-swap
uses `git update-ref --no-deref`. It does not read or mutate a working
tree or index, checkout a branch, create a remote, fetch, push, invoke
hooks or change other refs. Keep the direct branch dedicated and use
cooperating trusted local writers. The bare repository scope avoids
changing a checked-out branch. Do not rewrite the application's ref or
change its symbolic-ref kind concurrently; this does not provide an
atomic ref-kind lock against a repository administrator.

The mapping and branch identity are pinned in the journal. Use the same
mapping, repository, ref and original owner to reopen. An independent
writer that changes mapped values, even at the same revision, invalidates
the previous comparison. A writer that advances the ref during an
in-flight CAS prevents that write from being published. An unrelated
commit that predates a later read may remain untouched in the new tree.
A confirmed native CAS conflict returns false; other Git failures are
uncertain and must not be retried automatically. Retain the original
request key and recover the exact receipt, then explicitly undo with the
ordinary keyed lifecycle if permitted. Git history retains application
and journal content: do not place secrets there. The adapter bounds each
Git subprocess to 15 seconds and 8 MiB of output and each selected JSON
blob to 8 MiB, subject to the ordinary stricter Janus document limits.
Failed CAS can leave unreachable objects in local Git storage; no
distributed atomicity, remote synchronization, power-loss guarantee,
administrative security sandbox or reversal of external effects is
provided.

Actual native proof: `node qa/git-tree.mjs` (and optionally
`node qa/git-tree.mjs --sha256`) uses a pre-existing ordinary config
tree, independent scoring oracle, unrelated executable/symlink/document
entries, ordinary native independent Git writer, explicit nonwinning
multi-file approval, child exit after committed CAS, original-key
recovery and exact reversal. Original working checkout and index remain
byte-identical. The offline installed source and strict TypeScript proof
is `python3 -BS qa/git-tree-package.py /absolute/path/to/tsc`.

## Serve a storage adapter from a Fetch route

Use the Fetch route adapter with an application that already owns its
storage and authorization. It implements the existing Janus storage
frame, so Node, browser and Python clients can use the same endpoint.
No separate Janus server or database is required.

```js
import { fetchStorageHandler } from '@swirlcreative/janus/fetch-storage'

export async function POST(request) {
  return fetchStorageHandler(request, {
    authorize: async ({ headers, url, signal }) => {
      // Application-owned check: identify the user and select their store.
      return selectAuthorizedStore({ headers, url, signal })
    }
  })
}
```

`selectAuthorizedStore` is your own application function. It must return
the authorized storage object with `read` and `commit` operations, or
`null` to deny the request. Do not choose a storage owner from an
untrusted URL without verifying the caller's rights. The route returns
uncacheable responses and limits the request to 8 MiB. The default
five-second input deadline covers authorization and reading the frame,
not the application's transaction. An interrupted or failed reply does
not establish that a CAS failed; recover with the original decision key
before issuing another write.

The adapter uses ordinary WHATWG Request and Response objects. It does
not listen on a port, supply an authentication system, or change the
existing storage wire format. The separate package entry point requires
Fetch types; existing Compose imports do not acquire that dependency.

## Serve a storage adapter from a Python ASGI route

For a Python ASGI application, use the optional source SDK route rather than
hand-coding the existing NDJSON storage transport in each endpoint.

```python
from swirlcreative_janus_source.janus_asgi_storage import ASGIStorageHandler

async def authorize(context):
    # Your application authenticates the request, checks its resource access,
    # and returns the exact cooperating storage adapter, or None if denied.
    return await select_authorized_store(context)

storage_route = ASGIStorageHandler(authorize, input_timeout_ms=5000)
```

Mount `storage_route` as an HTTP ASGI application on your existing server.
The asynchronous authorizer receives immutable method, path, root path, query,
scheme and raw header metadata, including duplicate header values. It does not
receive the request body or a body reader. Select the actual authorized resource
in application code; do not trust an unverified path or header. The selected
storage supplies the existing awaitable `read()` and `commit(prior, next)`
operations and owns the exact snapshot, atomic state/journal transaction and
durability. The adapter adds no ASGI server dependency or database driver.

The route accepts POST with identity-encoded `application/x-ndjson`, reads
one complete body from the ASGI stream, checks any declared content length,
and limits the body to 8 MiB including LF. The input deadline covers
authorization and reading, not the application transaction. Authorizers
must cooperate with cancellation and must not block the event loop.
Malformed, unauthorized or incomplete requests do not reach storage.
The existing async frame handler checks the original wire and only a confirmed
storage result receives HTTP 200. Other statuses contain no private error
details and are not a definite negative CAS acknowledgement.

A disconnect observed before dispatch prevents the storage call. After dispatch
the route does not retry or deliberately cancel the application's transaction;
it suppresses a success response when it observes a disconnect. An external
server cancellation may still interrupt application code. Keep the original
owner and decision key, reopen the original resource and recover before another
mutation. The app/server owns its transaction, timeouts, concurrency and
upstream request limits; this is not a distributed transaction or independent
authentication system.

Run `python3 -B qa/asgi-storage-handler.py --disk` with an already installed
Uvicorn and Node for the local integration example. It exercises two ordinary
normalized SQLite applications, authorization and streaming controls, a real
HTTP disconnect after a committed approval, exact original receipt recovery
and reversal, and unrelated resource preservation. Uvicorn is a test-only
dependency and is not installed or required by the Janus SDK itself.

## Compare longer staged review histories with fewer copies

For a Python application that keeps many saved Compose reviews, opt in to
the staged journal experiment before creating your client:

```sh
JANUS_EXPERIMENTAL_STAGED_JOURNAL_COW=1 python3 your_app.py
```

The private stage still detaches the complete original storage pair and
detaches the replacement before calling the application's commit. Within
that stage it can borrow its own isolated journal and copy only the review
that an approval or reversal changes. Cross-review aliases and unfamiliar
containers conservatively fall back to the existing complete copy. Public
callback inputs/results, transaction state, existing receipts and ownership,
ranking, and storage wire formats are unchanged. The ordinary synchronous
provider and default behavior remain unchanged.

Two independent normalized SQLite applications using Python asynchronous
and staged synchronous Compose were compared through 1, 5 and 15 saved
reviews. The two sequential trial orders preserved exact journal, receipt
and decision identities. In the reverse-order trial the full four-case
lifecycle took 56.37 seconds without the option and 44.20 seconds with it.
At 15 reviews, compare time improved substantially in both applications;
some shorter-history operations were slower. This experiment improves
staged Python journal copy work, not arbitrary storage, JavaScript clients,
or simulation execution. Use ordinary JSON snapshots and the application's
existing authorization and transaction contract.

Reproduce the workload with `python3 -BS qa/staged_journal_benchmark.py`
under the two explicit environment values, and the ownership/recovery
controls with `python3 -BS qa/staged_journal_controls.py`. The measurements
are in `qa/staged_journal_qualification.json`. Leave the option unset or set
it to 0 to use the original staged copy behavior.

## Reduce copying for JavaScript Compose read paths

With the existing Node source SDK, applications that retain many saved
reviews can opt into a separate read-path optimization:

```sh
JANUS_EXPERIMENTAL_COMPOSE_READ_BORROW=1 node your_app.mjs
```

The option preserves the first detached state or selected saved-review copy
for application-owned storage. It removes only redundant copies of already
detached read-only results in the exact internal Compose identity-view path.
For the private memory provider, history builds the small card list without
cloning each full historical review. The returned cards are still detached.
Generic callbacks, external row validation, compare/adopt/undo mutation,
receipt and quote-batch behavior remain unchanged. The default remains off.

Nine isolated native trial runs across two ordinary applications and memory
and async storage modes preserved exact proof hashes and showed full
workflow wall-time medians roughly 9–11% lower, but individual compare
timings were mixed and peak RSS sometimes increased. Four additional exact
physical-source runs with quote batching off produced median full-workflow
wall time of 3,521→3,231 ms. Peak RSS was 222,074→222,860 KiB. At fifteen
saved reviews in memory the measured history card path took 6.40→0.04 ms
and 9.49→0.03 ms in the two applications. These results apply to the
sampled journal read paths, not arbitrary comparison or simulation work.

Run `node qa/compose-read-borrow-benchmark.mjs` and compare the explicit
0/1 values. The independent custody checks are in
`qa/compose-read-borrow-controls.mjs`; measured summaries are in
`qa/compose-read-borrow-qualification.json`. Keep the option unset or 0
if the application's own timings do not improve.

## Keep a local storage owner resident

When an application-owned executable serves many sequential storage operations,
you can keep one process alive rather than launching it again for each read
or commit. This is a separate opt-in transport with the same document
storage, compare, commit, journal and receipt semantics.

```js
import { residentDocumentStore, asyncDocumentSession } from '@swirlcreative/janus/compose'

const storage = residentDocumentStore('/absolute/python', ['-B', '/absolute/owner.py'])
const session = await asyncDocumentSession(storage, { owner: savedOwner })
try {
  const current = await session.state()
  // Run ordinary compare and approve operations.
} finally {
  session.close()
  storage.close()
}
```

The Python owner can reuse its own already-open storage connection:

```python
from swirlcreative_janus_source.janus_resident_storage import serve_resident_storage

serve_resident_storage(read=app.read, commit=app.commit)
```

A Node owner uses `await serveResidentStorage(app)` from the Compose package.
The application still owns the actual store, atomic compare-and-swap and
durable receipt journal. This trusted local process transport accepts exactly
one outstanding request. Each bounded NDJSON frame is prefixed with a
canonical request sequence number and a TAB; the reply must echo the sequence.
Keep stdout for protocol frames. The default deadline is five seconds per
request (configurable from 1 to 60,000 ms). The consumer owns the process and
closes it explicitly.

Malformed, unsolicited, mismatched, timed-out or incomplete responses close
the connection permanently. No request is implicitly replayed or reconnected.
If a commit's outcome is uncertain, open a new explicitly configured owner
and use the normal recovery operation with the original approval identity,
rather than submitting the mutation again. This is not a distributed
transaction or a way to isolate untrusted executables.

The original one-shot executable and HTTP transports remain available.
This is particularly useful for repeated local reads, comparisons and
commits against an application with an expensive process/database startup.
See [native file-backed controls](qa/resident-storage.mjs) for the same
inventory and work-order workflows under both transports.
