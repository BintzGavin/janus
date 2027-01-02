> Run these examples from the root of the source checkout with Python 3.12+ and Node 24. The direct launcher is `sdk/janus`; the optional packaged native Pipe client is not bundled. See the [source quickstart](README.md).

# Client guide · RC16 source

For local policy experiments, use the separate [Compose session APIs](COMPOSE.md). They run directly on the owning host and require no socket.

The stable subset for RC6 through RC16 is `janus.target/1` with one owner and one absolute project or socket path. Review, state, history, resume, inspection, approval, undo and the two keyed operations retain their wire names on `janus.ipc/1`. RC7 adds a client-side keyed receipt lookup using the existing inspection operation. This adds no write and no new server capability. The source release does not promise indefinite compatibility. Use matching SDK versions for the CLI and active provider processes.

For a C application or the isolated Python service wheel, see [Optional service clients](BRIDGE.md). The remainder of this guide uses the current source SDK.

The separate [Peer preview](PEER.md) uses an explicit Node API and test identities. The commands below retain their standard local behavior.

## Open one stream

From the source checkout, use the first command for the standard SDK or add the optional flag in the second command. The third command is for a separately installed native Pipe executable (not included in this source checkout). Run one at a time. Keep the owner ID recorded at enrollment separately from the descriptor.

```sh
sdk/janus stream "$TARGET" "$OWNER"
```

```sh
sdk/janus stream "$TARGET" "$OWNER" --prefer-pipe
```

```sh
/absolute/path/to/installed/januspipe "$TARGET" "$OWNER"
```

The flag is for callers of the JSON Lines launcher. Existing Python and JS functions keep their transports. A short native process reads only the descriptor with stdin set to /dev/null. A recognized socket target selects the installed Portal client. A project, missing executable permission or descriptor outside that probe's accepted form goes to the SDK for full validation. Other probe failures stop startup. Both clients check the supplied owner before use. Use immutable descriptors on private disk. No reconnect follows a connection or operation failure.

Each native exchange has one five-second socket deadline covering all blocks. The input line and outgoing request each have a 1 MiB limit. Include the protocol fields and newline when budgeting. The maximum socket reply is 8 MiB. Parsing occurs after reassembly. Portal also caps a document at 262,144 nodes and depth 256. Keep ordinary Janus inputs within the application limits. If parsing or delivery fails after dispatch, the outcome is uncertain. The client returns complete JSON results and stays open across operations. The application controls its own processes.

Wait for `{"ready":true}`. Send one complete JSON object per line. Wait for `result` or `error` before sending the next line. End input between calls to close. For the field-guide service, compare three options by score.

```json
{"op":"state","args":[]}
{"op":"review","args":[[{"order":"usage"},{"order":"density"},{"order":"small"}],"score","max"]}
{"op":"history","args":[]}
```

Use `inspect` with the returned ID to check the inputs and quotes. Only an approved eligible index can be adopted. Save the owner, review ID, chosen index and a unique request key durably outside this process before issuing the write. The following lines show the message shapes. Replace the placeholders. Use index 1 only when explicitly approved. Each subsequent mutation needs its own approval.

```json
{"op":"inspect","args":["REVIEW_ID"]}
{"op":"approveKeyed","args":["REVIEW_ID",1,"APPROVAL_KEY"]}
{"op":"recover","args":["REVIEW_ID","adopt","APPROVAL_KEY"]}
{"op":"undoKeyed","args":["REVIEW_ID","UNDO_KEY","APPROVAL_KEY"]}
{"op":"recover","args":["REVIEW_ID","undo","UNDO_KEY"]}
```

## Switch without replay

- Choose the SDK upfront for dense or slow responses. If the service itself exceeds its limits, pause and resolve that with the application owner. See [supported sizes](README.md#supported-scope). Both clients use the same JSON shapes for the seven operations above and `resume`. The native client checks the same socket protocol and keys. The SDK also supports registered project targets.
- If a keyed approval is stale, send `{"op":"resume","args":[]}` and compare the new revision. A new decision requires fresh approval.
- After interruption or an unexplained error, stop writes. Reopen the **same owner** using the SDK stream. Send only the appropriate `recover` request with the original ID and key. If the review ID itself is unknown, start with `history` and `inspect`. A missing receipt leaves the outcome unresolved. Retain the original request journal. Never automatically replay a mutation.
- A confirmed undo must reference the prior adoption event as parent. The undo request uses the original approval **key** as its third argument. Canceling the client cannot cancel a committed operation.

Run `python3 -BS qa/cross-client-source.py` for an actual source-only cross-client exercise across Node-owned JSON and Python-owned SQLite. It uses disposable fixture data and explicit fixture approval, verifies recovery from both languages, and undoes both changes.

## Make one isolated project

Keep the SDK import local to this isolated process. Do not add the SDK directory to a shared Python environment. The optional wheel uses a distinct import and serves socket targets only.

From the source checkout, create a dispatch project and pin its returned owner. This is separate from the original seed.

```sh
umask 077
mkdir study
python3 -BS examples/depot/depot.py seed study/start.db
python3 -IBS - <<'PY'
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path("sdk").resolve()))
import janus
project=Path("study/work").resolve()
meta=janus.register(project,"examples/depot/spec.json","study/start.db")
target=dict(schema="janus.target/1",owner=meta["owner"],project=str(project))
Path("study/target.json").write_text(json.dumps(target))
with janus.client(target) as c:
    choices=json.loads(Path("examples/depot/choices.json").read_text())
    h=c.review(choices,"cost","min")
    print(h["id"],h["winner"],h["quotes"])
PY
sdk/janus via study/target.json history
```

This creates a review, without adopting any schedule. Read all quotes. An approved choice may be any eligible zero-based index. The example command below uses index zero on this specific seed. Run it only after approving that choice and recording the decision ID and a unique request key outside the application.

```sh
read -r -p 'Approved decision ID: ' DECISION
export DECISION
node --input-type=module <<'JS'
import {client} from './sdk/janus.mjs'
const c=await client('study/target.json')
try {
  console.log(await c.approveKeyed(process.env.DECISION,0,'dispatch-001'))
} finally { await c.close() }
JS
sdk/janus via study/target.json recover "$DECISION" adopt dispatch-001
```

On an explicit reversal, persist a **new** key. The parent argument is the adoption request key. Compare the returned event's parent with the adoption event ID.

```sh
sdk/janus via study/target.json undoKeyed "$DECISION" reverse-001 dispatch-001
sdk/janus via study/target.json recover "$DECISION" undo reverse-001
```

## Portal source client

The [native Portal client](examples/portal-client/README.md) calls one bounded operation on the same registered application SDK, using the original owner and request key. It has actual JSON and SQLite source qualification, including lost-reply recovery. It does not require the optional persistent socket-based Pipe client.

## Rust source client

Use the [Rust path-dependency crate](sdk/rust/README.md) for a native registered-project client with explicit approval keys and exact receipt recovery. It builds offline without dependencies and has been checked against both JSON and SQLite, including real committed writes with deliberately lost replies. It is not a native socket or registry package.

## Blood source client

The [Blood source workspace](sdk/blood/README.md) includes a reusable native client library and separate example with no external Blood package dependencies. It was tested with Blood 0.0.28 and Clang 19 against both registered application providers, including cross-client receipt recovery and a committed write whose reply was deliberately lost. This is a trusted local source SDK, not arbitrary process or socket integration.

## Native typed decision helpers

Portal and Blood source clients provide typed review and receipt helpers while retaining their raw APIs. Use the [native source guide](https://github.com/BintzGavin/janus/blob/main/NATIVE-TYPED.md), including runnable JSON and SQLite examples, explicit decision selection and recovery. The npm/Python distributions do not include the native language toolchains.

## Programming surface

Use `with janus.client(target) as c` or `const c = await client(target)` with `await c.close()` in a finally block. Use one request at a time. Await all JS methods. For a TypeScript application import the installed `janus.mjs` with its adjacent `janus.d.mts`. An example declaration is `const c = await client<{policy:string},{cost:number,ok:boolean},{revision:number}>(target)`. Generics describe trusted payloads. They do not validate data.

### TypeScript from a source checkout

The same public `sdk/janus.mjs` module has adjacent `janus.d.mts` declarations. The checked-in [typed client](qa/client.mts) uses application-specific choices, quote and state types and awaits the SDK operations. From the repository root, using an independently installed TypeScript 5.9.3 compiler and Node 24:

```sh
tsc --strict --noEmit --module nodenext --target es2022 qa/client.mts qa/client-types.mts
python3 -BS qa/typed-source.py
```

The first command checks valid SDK calls and expected compile-time refusals for incorrect metrics, input types, receipt actions, keys and ambiguous target descriptors. The second runs the actual typed source client via Node 24's type stripping against a disposable registered Python-owned SQLite app; it checks review, explicit adoption, undo, cross-client receipt recovery and rejection of a mismatched owner. TypeScript is not bundled or required for the JavaScript/Python SDK. These tests cover the registered-project route, not socket integration or validation of untrusted application data.


| Python | JS and TS | Purpose |
|---|---|---|
| `state()` | `state()` | Current application view |
| `review(inputs,metric,order)` | same | Persist comparison, max by default |
| `resume()` | same | Re-evaluate the latest open review if its state changed |
| `history()` | same | List recommendations and superseded status |
| `inspect(id)` | same | Inputs, quotes, original view, request keys and committed events |
| `approve_keyed(id,i,key)` | `approveKeyed(id,i,key)` | Apply a specific unchanged eligible choice |
| `undo_keyed(id,newKey,parentKey)` | `undoKeyed(id,newKey,parentKey)` | Reverse an unchanged adoption |
| `recover(id,action,key)` | same | Read the exact original adopt or undo event, or raise if unavailable |
| `approve(id,i)` and `undo(id)` | same | Legacy unkeyed calls. Inspect these by ID |

An ordinary approval can return a replacement review with `changed:true`. No new selection is authorized by this. A stale keyed approval refuses. Use `resume()`, inspect the new review, and seek a fresh decision. A missing response is uncertain. Stop writes, reconnect to the same owner and use `recover` or `inspect`. Never retry automatically. Missing evidence cannot establish absence of a commit. An archived review cannot authorize new changes. Keep the original owner, decision ID and mutation keys until the outcome is reconciled. See [the source quickstart and scope](README.md) and [native client limits](BRIDGE.md).

## Bind a document inside an existing SQLite database

A Node application can store a JSON business document and its Janus receipts in one existing application-owned SQLite row. This uses the same document provider API as the local JSON file and does not require enrolling the entire database into Janus's registered relational provider.

```js
import {DatabaseSync} from 'node:sqlite'
import {bindSqliteDocument} from './sdk/janus.mjs'

const db = new DatabaseSync('warehouse.db')
// App-owned schema and row, created by the application only once:
// CREATE TABLE documents(id TEXT PRIMARY KEY, body TEXT NOT NULL)
// INSERT INTO documents VALUES('warehouse-A','{"revision":0,"stock":10}')

const app = {
  view: s => ({revision:s.revision,stock:s.stock}),
  quote: (s,x) => ({ok:Number.isSafeInteger(x.units) && x.units>0 && x.units<=s.stock,
                   shipped:x.units,remaining:s.stock-x.units}),
  apply: (s,x) => {s.previous=s.stock;s.stock-=x.units;s.revision++},
  undo: s => {s.stock=s.previous;delete s.previous;s.revision++}
}
const session = await bindSqliteDocument(db,app,{
  table:'documents',id:'warehouse-A',contract:'inventory/1',create:true
})
const review = session.review([{units:2},{units:7}], 'shipped','max')
// Inspect before approving a specific index with a unique request key.
session.close()
db.close()
```

Use `create:true` only for initial enrollment of a fresh row. Reconnect with the original table, ID and contract, omitting create. The application controls and closes the Node 24 DatabaseSync connection; Janus does not close it. Use an idle connection and a table with a unique text `id` and JSON text `body`; Janus does not create or migrate the table. The reserved `_janus` object in that row contains the original owner and its review/receipt metadata.

Each commit compares the full previous JSON text (not just a revision number), takes an SQLite write transaction, updates exactly one row, verifies the resulting text, and commits. A concurrent change stops the write; it is never automatically retried. This includes another application edit with an unchanged revision. Different rows have distinct identities, and other tables remain application-owned. Use ordinary SQLite durability settings appropriate for the deployment. The provider coordinates one document row with its receipts, not arbitrary writes across separate resources or external effects.

The runnable `node qa/sqlite-document.mjs` test uses an actual WAL database with two application rows, unrelated orders, two independent connections, explicit adoption, reopen/recovery, reversal, concurrent editing, a separate process that exits after committing without replying, and a rollback control. No service socket is needed.

### Python and Node can open the same document row

Python offers the native `bind_sqlite_document` interface over the same SQLite JSON document and receipt format. Use a caller-owned idle `sqlite3.Connection` and equivalent trusted Python callbacks. No Node process is required for Python's local owner.

```python
import sqlite3
from types import SimpleNamespace
from janus import bind_sqlite_document

db = sqlite3.connect("warehouse.db")
app = SimpleNamespace(
    view=lambda s: {"revision": s["revision"], "stock": s["stock"]},
    quote=lambda s, x: {"ok": 0 < x["units"] <= s["stock"],
                        "shipped": x["units"]},
    apply=lambda s, x: s.update(previous=s["stock"],
                                stock=s["stock"] - x["units"],
                                revision=s["revision"] + 1),
    undo=lambda s: s.update(stock=s.pop("previous"),
                            revision=s["revision"] + 1),
)
with bind_sqlite_document(db, app, table="documents", id="warehouse-A",
                          contract="inventory/1") as session:
    print(session.state())
db.close()
```

Use the same clock name, eligibility gate and contract as the Node owner. On a new unenrolled row, explicitly supply `create=True` once. The two implementations canonicalize supported JSON values and receipt evidence identically: ASCII keys, well-formed Unicode text, booleans, null and signed safe integers (absolute value at most 2^53-1), with the existing size and nesting constraints. Callback implementations are application-owned and must have equivalent semantics; adoption rechecks the selected projection.

The actual cross-runtime test `python3 -BS qa/sqlite-document-cross.py` enrolls both ways, creates in Python and adopts in Node, creates in Node and adopts in Python, recovers and reverses from the other runtime, retains Unicode state, and recovers after separate Node and Python processes commit and exit without returning a reply. It also verifies a competing same-revision edit, transaction ownership and row isolation. This is native local interoperability: not a generic snapshot of arbitrary Python/Node process memory.

The local SQLite document adapter rejects ordinary SQL trigger or foreign-key changes to additional rows in the same transaction, even when the target JSON body is correct. Both native implementations use an explicit abort-on-conflict UPDATE and compare the connection's total-change counter before and after that single-row update. This prevents the table's default REPLACE policy from deleting a conflicting row, and rolls back ordinary extra trigger or foreign-key mutations. Use trusted ordinary SQLite tables rather than virtual tables or schemas with external side-effecting functions or callbacks; the adapter cannot undo effects outside the SQLite transaction.

## Bind an existing local JSON file from Python or Node

For applications that already store a small document on disk, Python and Node can use the same independent file, without wrapping it in a service or importing it into a database. Like the SQLite row binding, the application supplies its own view, quote, apply and undo callbacks.

```python
from janus import bind_json
# app supplies the same callbacks as the SQLite example above.
with bind_json("warehouse.json", app, contract="inventory/1", create=True) as session:
    review = session.review([{"units": 2}, {"units": 7}], "shipped")
    print(review)
```

The Node equivalent is `await bindJson("warehouse.json", app, {contract:"inventory/1", create:true})`. Start with one existing, dedicated regular UTF-8 JSON file on a local Linux filesystem (no symbolic or hard links). Enroll just once. Later sessions omit create and retain the same callbacks, contract and owner. Both SDKs use the reserved `_janus` receipt object and the same persistent `.janus.lock` sidecar. All cooperating writers must honor that lock; do not unlink it while the application uses the document.

The Python binding uses the standard library's nonblocking file lock, exact previous-text comparison, synced temporary file, atomic replacement and directory sync. Node uses the same Linux flock protocol. A competing writer stops the attempted change; an uncertain write must be recovered against the original owner and request key. A read or comparison can race with a later edit, so adoption still checks the original application revision and projection. This is for local cooperating writers, not a general distributed file lock.

Run `python3 -BS qa/json-document-cross.py` for the checked-in field-guide manifest example. It exercises both enrollment directions, both runtimes reviewing and committing to the same file, recovery after committed processes exit without a reply, exact reversal, Unicode metadata, interprocess lock contention, and stale compare-and-swap refusal. It stages manifests only; no files are delivered.


## Import the locally installed JavaScript source package

Follow the local npm pack/install steps in the [README](README.md). The ESM entry is `@swirlcreative/janus`; `@swirlcreative/janus/compose` is the direct JSON Compose API. The package includes the source CLI and Python implementation used by registered Python-owned applications. It does not bundle native SDK libraries, a Python wheel or third-party database drivers. Run the supplied `node_modules/.bin/janus` launcher from an application directory. TypeScript declarations are included for the main SDK and the Compose subpath.

Direct local providers returned by `memoryProvider`, `bindJson` and `bindSqliteDocument` can recover an exact receipt themselves:

```js
const receipt = session.recover(reviewId, 'adopt', originalApprovalKey)
```

Supply the same owner, review ID, action and key from the original request. A different key or missing receipt is rejected. Recovery does not send another mutation. For an in-memory provider, history lasts only as long as that owner process; file and SQLite providers retain their receipts across process restarts. Registered `client(target)` recovery remains asynchronous.

The test `python3 -BS qa/npm-source.py` builds the source tarball, checks its contents and notices, installs it offline into a fresh unrelated Node project and exercises the actual installed ESM API and symlinked CLI, both Compose profiles, registered Node/Python cross-client recovery and all three direct local providers. No optional native binaries or service socket are needed.


## Install the Python source SDK

Build and install the local wheel with the commands in the [README](README.md). Import from the package namespace instead of putting the SDK directory on `sys.path`.

```python
from swirlcreative_janus_source import janus
from swirlcreative_janus_source.janus_compose import Session

with janus.client(target) as client:
    print(client.state())
```

`janus.bind_json` and `janus.bind_sqlite_document` are native in-process provider bindings, including keyed recovery. Compose's direct SQLite `Session` uses the same implementation as the source checkout, including worker-process comparisons. To run the source Compose CLI from an installed Python environment:

```sh
python -m swirlcreative_janus_source.janus_compose_cli start sqlite repairs
```

The wheel includes the JavaScript sibling modules so registered Node owners and JSON Compose use the same source protocol. Node 24 is required for these routes. The package does not modify the global import path or claim the unrelated top-level `janus` package name. It is distinct from the optional native socket-client wheel described in BRIDGE.md, and includes no compiled artifacts. Existing direct checkout scripts retain their original imports.

Run `python3 -BS qa/python-source-package.py` with the local build tools already available. It builds and checks the wheel, installs it without an index into a fresh Python environment, uses installed Python and bundled Node clients for both registered app owners, exercises direct JSON and SQLite bindings, runs JSON Compose and parallel SQLite Compose against actual state, and confirms no collision with a pre-existing top-level module name. The qualification is on Linux rather than all platforms supported by an ordinary pure-Python wheel tag.

## Durable application-side decision intents (registered projects)

When a review UI and its executor are different processes, use
`DecisionJournal` to retain explicit selections and request keys through
worker restarts. Import from `janus_intents` in source or from
`swirlcreative_janus_source.janus_intents` in an installed local wheel.

Use a dedicated caller-owned, idle file-backed SQLite connection with default
transaction/row control and `PRAGMA synchronous=FULL`. The caller closes the
connection. Create the journal once, then reopen without the creation flag.
Do not manually edit its table, install triggers on it, or bypass its recorded request keys.

```python
journal = DecisionJournal(db, create=True)
intent = journal.record_adoption(target_descriptor, review_id, selected_index)
# In a separately invoked worker, reopen DecisionJournal(db).
record = journal.dispatch(intent["id"])
```

In Node 24 or later on the qualified Linux host, import
`DecisionJournal` from `@swirlcreative/janus/intents` (the source entry is
`sdk/janus_intents.mjs`). Pass a pinned registered-project target object,
not a descriptor filename. The application owns the database connection.

```js
import { DatabaseSync } from 'node:sqlite'
import { DecisionJournal } from '@swirlcreative/janus/intents'

const db = new DatabaseSync('ui-intents.db')
db.exec('PRAGMA synchronous=FULL; PRAGMA busy_timeout=10000')
const journal = new DecisionJournal(db, { create: true })
const intent = journal.recordAdoption(pinnedTarget, reviewId, selectedIndex)
// In a separately invoked worker, reopen with new DecisionJournal(db).
const record = await journal.dispatch(intent.id)
db.close()
```

The same SQLite journal can be reopened by Python or Node. Do not pass a
transaction-active connection. The Node class provides synchronous recording,
`get`, `list` and `recordUndo`; `dispatch` and `reconcile` are asynchronous.

Recording is separate from dispatch: it stores the caller's explicit choice
and original registered-project descriptor, owner, review and fresh request
key, without contacting the provider. It is not authentication or
authorization. The owner still checks review eligibility and staleness.

A worker first commits a local atomic staged-to-uncertain claim, then makes
one adoption or reversal call. Competing executors cannot redispatch the
same intent. Matching original-owner recovery and inspection confirm the
receipt. `get(id)` and `list()` return journal records. A confirmed receipt
remains locally available even while the original provider is unreachable.
It represents a historical decision, not the current business state.

After a worker error or crash, do not redispatch. Use
`journal.reconcile(id)` to read only the original owner, review, action
and key. Missing evidence leaves the intent uncertain, including a crash
before the provider call. This deliberately provides no automatic retry or
fallback. An explicit reversal uses Python `journal.record_undo(adopt_intent_id)` or Node `journal.recordUndo(adoptIntentId)`
and a separate dispatch with a new key and the exact original receipt parent.

The registered-project methods support local Node-owned JSON and Python-owned
SQLite projects, not service sockets or arbitrary remote endpoints. The separate
Compose methods below borrow an existing application-owned session. The journal is not a scheduler, distributed
transaction or tamper-proof record. The caller supplies trusted storage and
descriptor; provider transport remains responsible for its own operation.

Run `python3 -BS qa/decision-intents.py` for a real worker restart and
receipt-recovery example. The fixture includes a committed mutation followed
by child exit before local receipt recording, the original owner recovery,
an explicit reversal and two competing worker processes.
Run `python3 -BS qa/decision-intents-cross.py` to exercise both languages
against real JSON and SQLite owners, including a Node worker exiting after
provider commit but before local confirmation and competing Python/Node
workers. `python3 -BS qa/decision-intents-npm.py` repeats this with the local
npm package installed offline.

### Durable handoff for application-owned Compose sessions

Use the same durable, caller-owned SQLite intent table if a UI stages a
Compose decision and a separate worker owns the actual application storage.
This extends the handoff beyond registered-project targets to a trusted
existing asynchronous Compose session backed by your cooperating storage
adapter. No journal migration or new service is required.

```js
const review = await session.inspect(reviewId)
// Present this inspected evidence to the operator. After explicit approval,
// store the selected index and its exact archived evidence pin:
const intent = journal.recordComposeAdoption('dispatch-west', review, chosenIndex)
// In another process, open the same application resource and original owner.
// The application resolves the resource ID, not Janus:
const confirmed = await journal.dispatchCompose(intent.id, 'dispatch-west', reopenedSession)
```

Python uses `record_compose_adoption(resource, inspection, index, key=...)`
and `await dispatch_compose(intent_id, resource, session)` with an existing
`async_compose_document_client`. Its inspection and original owner can come
from a Node-created Compose review. The record methods never call the provider.
The durable tagged Compose target stores the opaque application resource ID,
original owner, exact evidence pin, review ID, index and unique key. Keep
the resource ID stable and map it to the same trusted storage in the
application; it is not a URL, pathname, authentication credential or automatic
resolver. The journal does not create, open, close or authenticate the borrowed
session. Use one outstanding operation per session.

Recording validates the inspected evidence and selected eligible branch.
Dispatch requires the original resource and owner, atomically claims the
record once, then re-inspects the exact recorded evidence pin, derived canonical input alternatives, displayed
metrics, quotes and ranking before issuing an explicit approval. Confirmation
correlates the original key, selected state/input/quote and independently
recovered receipt with the acknowledgment. A changed review or a lost
acknowledgment leaves the claim uncertain; never redispatch. Use
`await journal.reconcileCompose(id, resource, reopenedSession)` or
`await journal.reconcile_compose(id, resource, reopened_session)` to resolve
the original key only. A missing receipt stays uncertain. Use the ordinary
`get`/`list` to access locally recorded historical receipts when the provider
is offline, and `recordUndo`/`record_undo` to explicitly stage a fresh
reversal of a confirmed adoption. Dispatch the reversal with the same
Compose-specific method and original resource. Registered-project and
Compose-specific dispatch methods reject the other target kind before a
claim. In TypeScript, narrow the returned intent target by its `schema` if
reading a mixed journal.

The application still owns authentication, storage selection, deadlines and
authorization. This is no scheduler, distributed transaction, automatic
retry, or defense against a malicious application/storage owner. The
existing trusted Compose implementation remains responsible for exact
state and metadata CAS. Qualification is real local Node/Python normalized
SQLite application storage and the original durable intent table, not every
possible external adapter. Run `python3 -BS qa/compose-intents.py` or
`TSC=/absolute/path/to/tsc python3 -BS qa/compose-intents-package.py` for the
installed package and TypeScript proof.

## Awaitable application-owned Python storage

An asyncio application with an awaitable transaction driver can use the
optional async provider without blocking the event-loop thread on storage
I/O. Import from `janus_async_document` in a source checkout or
`swirlcreative_janus_source.janus_async_document` with the installed wheel.

```python
storage = ApplicationStorage()  # supplied by your application
s = await async_document_provider(storage, app, contract="repairs/1", create=True)
owner = s.owner  # retain independently before later decisions
review = await s.review([{"hours": 3}, {"hours": 7}], "scheduled")
receipt = await s.approve_receipt_keyed(review["id"], chosen_index, approval_key)
s.close()

# Reopen the original resource with its saved identity.
s = await async_document_provider(storage, app, contract="repairs/1", owner=owner)
receipt = await s.recover(review["id"], "adopt", approval_key)
```

The application supplies the existing trusted synchronous `view`, `quote`,
`apply` and `undo` callbacks. Only the storage boundary is awaited, not
policy CPU work. The caller owns storage. `storage.read()` must return an
isolated consistent snapshot `{"state": document, "meta": metadata, ...}`,
omitting meta before first enrollment. Additional adapter identity/token
fields stay with the original snapshot. `storage.commit(prior, next)` must
compare the entire original resource, state, metadata and identity, then
atomically publish the next business state and journal in that resource.
Return literal True only after confirmed commit, and False only after
confirmed nonpublication. Throw on uncertainty. Competing writers must
advance application revisions; the CAS also detects same-revision content
changes. A normalized-table mapping is possible; no JSON-row migration
is required.

The provider evaluates with the existing Python engine on a detached snapshot
and awaits at most one application CAS per operation. The receipt returned
by a confirmed commit is exact, not refetched. Only explicit keyed adoption
and reversal are available. Concurrent CAS losers are not retried.

A commit exception, nonboolean result, or cancellation during the commit
await quarantines writes on that handle. Cancellation propagates. Recover
read-only using the original owner's review/action/key, and reopen before
making a new decision. Missing evidence does not authorize resending an
uncertain mutation. The caller must ensure its adapter can settle/reconcile
any in-flight transaction before proceeding. CommitUncertain.owner identifies
an attempted enrollment, not proof of enrollment. A canceled enrollment
must be inspected in the original trusted journal before retry.

Close is synchronous, refuses while an operation is active, and does not
close caller storage. There is one outstanding operation per handle; separate
handles compete through application CAS. The existing synchronous Python
API and common provider metadata are unchanged.

`python3 -BS qa/async-document-provider.py` exercises actual normalized
SQLite repair tables with a dedicated application-owned thread, an independent
ordinary synchronous-engine oracle, real CAS conflict, lost acknowledgement
and task cancellation after commit, exact original-owner recovery and undo,
and unchanged second-tenant data. This is a local application adapter
qualification, not an included remote driver, distributed atomicity, or
external-effect rollback.

## Native Python application-scored drafts

Both `ComposeDocumentClient` and the awaitable document client support `compare_drafts` using trusted synchronous Python proposal and score callbacks, explicit metric, constraints and application policy identity. The resulting same-owner recorded evidence is inspectable and adoptable by Node but has no replayable JS source. See [native Python scoring](COMPOSE.md#compare-data-drafts-with-native-python-application-scoring) for the complete workflow and recovery limits.

## Coordinate multiple existing JSON documents from Python

Use `SQLiteJSONDocumentProjectionStore` and `AsyncSQLiteJSONDocumentProjectionStore` from `janus_sqlite_json_documents` to project several existing JSON TEXT documents under one logical write field and a separate application-owned revision. They use the same mapping identity, raw CAS and receipt journal as the Node adapter. See [the complete mapping and reciprocal recovery example](ASYNC-DOCUMENT.md#reopen-the-same-json-document-group-from-python). The awaitable wrapper performs local blocking SQLite I/O on the caller's connection; no remote transaction is introduced.

## Normalized application tables (Python SQLite)

Use `SQLiteProjectionStore` when your local Python application already stores
ordinary state across relational tables, rather than in one JSON document.
The application owns its database schema, selects a complete deterministic
projection and maps the selected change back to its own rows. Provision the
same journal table as the [Node SQLite projection adapter](ASYNC-DOCUMENT.md#normalized-application-tables-node-sqlite)
in your application migration:

```sql
CREATE TABLE main.janus_projection_journal (
  resource TEXT PRIMARY KEY NOT NULL,
  body TEXT NOT NULL
) STRICT, WITHOUT ROWID;
```

For example, an existing repair application selects a team and its jobs.
The mapper is trusted application code, not a Janus migration:

```python
from swirlcreative_janus_source.janus_sqlite_projection import AsyncSQLiteProjectionStore
from swirlcreative_janus_source.janus_async_document import async_document_provider

def read_state(db):
    revision, capacity = db.execute(
        "SELECT revision, capacity FROM teams WHERE id=?", ("atelier",)
    ).fetchone()
    jobs = [dict(id=id, hours=hours, scheduled=bool(scheduled))
            for id, hours, scheduled in db.execute(
                "SELECT id,hours,scheduled FROM repairs WHERE team=? ORDER BY id COLLATE BINARY",
                ("atelier",))]
    return dict(revision=revision, capacity=capacity, jobs=jobs)

def write_state(db, next, prior):
    # This application permits scheduling existing job identities only.
    if [(j["id"], j["hours"]) for j in next["jobs"]] != [
            (j["id"], j["hours"]) for j in prior["jobs"]]:
        raise ValueError("job identities changed")
    for j in next["jobs"]:
        if db.execute("UPDATE repairs SET scheduled=? WHERE team=? AND id=?",
                      (int(j["scheduled"]), "atelier", j["id"])).rowcount != 1:
            raise ValueError("missing repair")
    if db.execute("UPDATE teams SET revision=?,capacity=? WHERE id=?",
                  (next["revision"], next["capacity"], "atelier")).rowcount != 1:
        raise ValueError("missing team")

# db is the application's existing idle sqlite3.Connection.
# app supplies equivalent trusted view, quote, apply and undo callbacks.
storage = AsyncSQLiteProjectionStore(db, resource="atelier",
                                     read_state=read_state, write_state=write_state)
s = await async_document_provider(storage, app, contract="repair.dispatch/1", create=True)
owner = s.owner  # retain separately with application/resource identity
# Review, choose, adopt explicitly, and use the existing keyed receipt methods.
s.close()

s = await async_document_provider(storage, app, contract="repair.dispatch/1", owner=owner)
# Recover the original request key before any further write after a lost acknowledgement.
```

In a source checkout import the same classes from `janus_sqlite_projection`.
The synchronous `SQLiteProjectionStore` exposes `read` and `commit` for
the existing `document_provider`; the awaitable wrapper uses the same code
and the explicit owner-pinning and uncertain-write quarantine of
`async_document_provider`. This wrapper still executes blocking SQLite I/O
on the caller's thread; a genuinely asynchronous driver needs its own adapter.

The store uses a consistent read transaction and `BEGIN IMMEDIATE` for
publication. It compares the entire projected state and exact prior journal
text, including ordinary edits without a revision bump. On a changed
projection, the revision must advance exactly once, the synchronous mapper
must return None and reproduce the requested state, and the journal must
remain unchanged until publication. State and journal are committed together.
A definite conflict returns False without writing; a commit exception is not
authorization to replay the mutation. Both Python and Node adapters use the
same resource and journal format and existing provider metadata, so equivalent
trusted callback contracts can be opened by either runtime without conversion.
Always verify the original owner before mutation.

Use an idle connection and ordinary trusted SQLite tables. Callbacks must not
issue transaction control, DDL, PRAGMAs, journal writes, other-connection writes
or external side effects. Include all relevant application data, use stable
row ordering and a nonnegative safe-integer revision. The adapter does not
verify arbitrary mapper effects outside that projection, own the connection,
or change its durability settings. No distributed atomicity is implied.

Run `python3 -BS qa/sqlite-projection-cross.py` with Python 3.12+ and Node 24+
for the cross-runtime normalized repair fixture. It exercises real separate
connections, Python review and Node adoption, Node review and Python adoption,
both no-ACK process exits, original keyed recovery/undo, same-revision editing,
partial mapper rollback and journal-trigger rejection, with unrelated rows
preserved.

### Declarative normalized table projection (Python SQLite)

For a fixed-membership resource whose existing rows need only selected field
updates, use the same declaration as JavaScript instead of writing mapping
callbacks:

```python
from swirlcreative_janus_source.janus_sqlite_table_projection import (
    SQLiteTableProjectionStore, AsyncSQLiteTableProjectionStore,
)

storage = AsyncSQLiteTableProjectionStore(
    db, resource="medialab-1",
    revision={"table": "labs", "keyColumn": "id", "key": 1, "column": "rev"},
    collections={
        "requests": {
            "table": "requests", "scopeColumn": "lab", "scopeValue": 1,
            "keyColumn": "id",
            "fields": ["id", "minutes", "priority", "assigned", "label"],
            "writable": ["assigned"],
        },
        "staff": {
            "table": "staff", "scopeColumn": "lab", "scopeValue": 1,
            "keyColumn": "id", "fields": ["id", "capacity"], "writable": [],
        },
    },
)
```

The application's idle sqlite3 connection and existing
`main.janus_projection_journal(resource,body)` remain caller-owned. The
declarative helper defaults to ordinary distinct main tables (or explicitly
partitioned scopes) and checks named writable columns, reads a deterministically key-sorted snapshot, and issues updates
only to changed eligible fields and the exact revision row. Row membership,
keys, ordering and read-only fields cannot change through the mapper. Every
changed row and the revision must update exactly once; extra trigger or
cascade changes are rejected and rolled back with the journal. The same
resource, typed keys and declaration bind to the same fingerprint as Node's
`sqliteTableProjectionStore`. Field and writable column order is immaterial;
collection order remains part of that identity. Keep the returned opaque
snapshot fields unchanged. An unbound or differently bound journal cannot be
silently enrolled or reopened with this helper.

#### Opt-in owned row membership

For a resource that really owns every row in a scoped collection, both Node
and Python accept the additional collection option `membership: "owned"`.
This is not a migration of existing fixed-membership journals: keep their
declarations unchanged, or explicitly enroll a fresh resource.

For example, the application owns all fields of these dispatch assignments:

```sql
CREATE TABLE jobs(
  depot TEXT, id INTEGER, minutes INTEGER NOT NULL CHECK(minutes > 0),
  label TEXT NOT NULL, assigned TEXT,
  PRIMARY KEY(depot,id)
) STRICT, WITHOUT ROWID;
```

With the usual revision-row mapping, the owned collection declaration in
JavaScript (same keys in Python) is:

```js
jobs: {
  table: 'jobs', scopeColumn: 'depot', scopeValue: 'west', keyColumn: 'id',
  fields: ['id', 'minutes', 'label', 'assigned'],
  writable: ['assigned'], membership: 'owned'
}
```

A trusted policy can return a complete replacement array: remove a cancelled
job, retain and assign an existing job, and append a fully specified new job.
Return rows in ascending SQLite binary key order. Surviving rows require
unchanged key and read-only fields; inserts supply every declared field,
including the initial values of otherwise read-only fields; scope is supplied
only by the mapping. A key absent from the replacement is a deletion; a new
key is an insertion, not a key update. Policies control whether such actions
are allowed as part of their existing business rules. Explicitly adopt a
review; undo can reconstruct the exact original fully owned rows if the
owner still matches the saved adoption and the database accepts the reversal.

The initial supported shape is deliberately narrow: ordinary main-schema
`STRICT, WITHOUT ROWID` tables, exactly the two scope/key primary-key columns,
and all persisted columns included in the mapping (scope plus declared
fields). All columns must be declared INTEGER or TEXT; generated/hidden
columns, omitted fields, views and ordinary rowid tables are refused. Keep
`PRAGMA foreign_keys=ON` on the idle application connection. Main/temp
triggers targeting an owned table are refused, including triggers added
after enrollment. A table definition hash is part of the opt-in mapping
identity and checked on each transaction. The mapper rejects duplicate
keys, invalid scalars, changed read-only surviving fields and unexpected
write counts; constraint or cascade failures and postwrite mismatches roll
back the entire local SQLite transaction including the journal. Scope
bindings and unrelated tenants remain unchanged. No promise of arbitrary
multi-table constraint ordering, external side effects, cross-database
atomicity or universal rowid/DDL migrations is made.

Run `python3 -BS qa/sqlite-owned-membership.py` for the actual dispatch
application with Node/Python cross-runtime adoption, explicit nonwinner,
same-key recovery after both committed processes exit without acknowledgement,
reversal and native failure controls. Run
`python3 -BS qa/sqlite-owned-membership-package.py` for the same qualification
using isolated offline-installed Node and Python packages.

Use TEXT, NULL and actual SQLite INTEGER values in the portable safe-integer
range, excluding Python bool, REAL and BLOB values. Key/scope values are safe
integers or nonempty NUL-free text. The Python helper rejects REAL storage
even if its numeric value is an integer. Node DatabaseSync represents an
integral REAL such as 12.0 as the JavaScript Number 12; the existing Node
helper can accept that value and SQLite REAL affinity can store the next
integer update as REAL again. Use actual INTEGER storage to share the
mapping with Python. The existing Node behavior is unchanged. At most eight collections, 32 projected fields per
collection and 10,000 rows total; existing journal and state size limits also
apply. Include all behavior-relevant fields. This is a trusted fixed-row
mapping, not schema discovery, arbitrary table writes, an authorization
layer or a database migration. For more flexible application mappings use
the callback projection store. The awaitable wrapper still executes blocking
SQLite I/O on its calling thread.

Use the synchronous class with the existing document provider, or the
awaitable class with the existing async provider or the
[Python saved-decision consumer](CROSS-JSON-DECISIONS.md#awaitable-python-decision-consumers).
The application must retain the original owner and exact decision request key.
Python can adopt and reverse saved eligible Node Compose choices; it does
not evaluate or replay the original JS policy through this adapter.

Run `python3 -BS qa/sqlite-table-projection-cross.py` for a real normalized
SQLite cross-runtime fixture with independent process exits after commit,
nonwinner selection, original-key recovery and reversal, stale state,
trigger rollback and unrelated resource isolation.

### Awaitable local executable storage consumer (Python)

Import `ExecutableDocumentStore` from
`swirlcreative_janus_source.janus_executable_store` to connect the existing
awaitable Python document provider or saved Node Compose decision consumer
to a trusted application executable. See the
[executable consumer example and wire boundaries](ASYNC-DOCUMENT.md#application-executable-storage-consumers-in-python).

### Awaitable HTTP storage consumer (Python)

Import `HttpDocumentStore` from
`swirlcreative_janus_source.janus_http_store` to connect an awaitable
document provider or saved Node Compose decision consumer to a trusted
application endpoint. For direct verified HTTPS, explicit headers, framing,
deadline and recovery semantics, see
[the Python HTTP storage consumer](ASYNC-DOCUMENT.md#application-http-storage-consumers-in-python).

For native Portal consumers of previously saved Node Compose JSON decisions,
use the separate [native saved-decision module](NATIVE-TYPED.md#native-portal-saved-compose-decisions).
It opens only an existing owner through the configured trusted executable
or HTTP storage adapter; policy evaluation and explicit comparison remain
with the Node application.

For C11 and C++17 applications consuming saved Node Compose decisions, see
[native saved Compose decisions](BRIDGE.md#native-saved-compose-decisions).
The separate native handle uses the same trusted owner/configuration bridge,
returns explicit keyed receipts, and requires reopening on an unconfirmed
outcome. No native policy execution or new storage authority is introduced.

For Blood applications, the separate [saved Compose decision source package](sdk/blood/README.md#consume-an-existing-saved-compose-decision) exposes typed inspection, explicit approval, original-key receipt recovery and reversal through the same trusted configuration bridge. It does not evaluate policies or replace the existing Blood registered-project or resident clients.

### Read-only normalized SQLite views

A declarative normalized table mapping can include a trusted main-schema SQL
view as a read-only collection. This is useful when the application's decision
needs context from an existing join, such as work-bay capacity and certification,
without copying those rows into a separate staging table.

Use `view` instead of `table` and specify an empty writable list. For example,
the same configuration object is accepted by Node and Python:

```json
{
  "view": "available_bays",
  "scopeColumn": "workshop",
  "scopeValue": "north",
  "keyColumn": "id",
  "fields": ["id", "capacity", "cert"],
  "writable": []
}
```

Keep the resource revision and writable collections mapped to ordinary main
tables. A view can never be a revision target or a writable collection; no
INSERT, UPDATE, DELETE or arbitrary SQL statement is issued against it. Existing
scope, typed keys, unique row membership, size and portable scalar boundaries
apply. Select stable, deterministic views with unique keys, supplied and
controlled by the trusted application. Use INTEGER, TEXT and NULL values for
cross-runtime portability.

The mapping fingerprint includes the exact SQLite-stored definition of every
view selected this way. On every transactional read/commit snapshot the provider
checks the selected view still has that definition. Ordinary table-only mapping
fingerprints and metadata are unchanged.

The view's rows are part of the same projected state and atomic journal CAS.
An independent capacity or certification edit with no revision bump still
makes a previously prepared review stale. If the application changes a view
definition, an existing handle refuses it and a newly configured handle cannot
silently rebind the old journal. The selected view definition is pinned, not a
recursive hash of every table or view it depends on; trust and schema management
remain application concerns. Dependent view data still participates in exact
state comparison. If the proposed ordinary-table mutation itself changes
read-only view output, the exact post-write snapshot refuses and rolls back the
application rows and journal. This is a stable read-context feature, not a
computed-state update or an authorization policy.

See [the joined workshop fixture](qa/view-projection-fixtures/view-schema.sql),
`python3 -BS qa/sqlite-view-projection.py` and
`node qa/sqlite-view-projection-controls.mjs` for real cross-runtime adoption,
original-key recovery/reversal after committed child exits, view drift,
duplicate keys, and dependent-view rollback.

The installed source-package check also compiles the view, table and existing
client TypeScript examples with strict checking when an installed TypeScript
compiler is supplied:

```sh
TSC=/absolute/path/to/typescript/bin/tsc python3 -BS qa/sqlite-view-projection-package.py
```

It checks inferred projected fields and disallows writable view fields and
mixed view/table selectors. This is compile-time API guidance; the runtime
mapping and transaction checks remain authoritative.

### Partition scopes in one existing SQLite table

Use `partitioned_tables=['inventory']` with `SQLiteTableProjectionStore` or `AsyncSQLiteTableProjectionStore` to map at least two distinct typed scope values of one existing ordinary table. Each named collection must declare the same complete fields, writable set, scope and key columns. The table must be `STRICT, WITHOUT ROWID` with a composite scope/key primary key, foreign keys enabled, and no main/temp triggers. This opt-in covers fixed membership; views, owned membership and revision-table overlap are excluded.

For example, group the named `west` and `east` scopes as `groups={'transfer': ['west', 'east']}` while keeping one physical inventory table. Janus reads those scopes and commits the changed rows and journal in one SQLite transaction. Comparisons use BINARY semantics; a compatible index may allow scoped lookup. The original mapping fingerprints remain unchanged for users who do not opt in. See the [Node mapping example](ASYNC-DOCUMENT.md#partition-scopes-in-an-existing-table) and local `qa/sqlite-partitioned-cross.py` cross-language file-backed recovery and reversal test.

### Group normalized collections into one logical draft

A decision sometimes must change two dependent tables together, such as shift
assignments and the worker minutes reserved for those assignments. Keep the
existing declarative collection mappings, and add an optional grouping:

```js
const storage = sqliteTableProjectionStore(db, {
  resource: 'rota-north',
  revision: {table:'teams',keyColumn:'id',key:'north',column:'rev'},
  collections: {
    shifts: {table:'shifts',scopeColumn:'team',scopeValue:'north',keyColumn:'id',
      fields:['id','minutes','worker'],writable:['worker']},
    reservations: {table:'reservations',scopeColumn:'team',scopeValue:'north',
      keyColumn:'id',fields:['id','minutes'],writable:['minutes']},
    staff: {table:'staff',scopeColumn:'team',scopeValue:'north',keyColumn:'id',
      fields:['id','capacity'],writable:[]}
  },
  groups: {schedule:['shifts','reservations']}
});
```

The same options are supported in Python. The projected state now has
`schedule: {shifts: [...], reservations: [...]}` and ungrouped `staff`
alongside `revision`. Compare and explicitly adopt complete replacements of
the logical `schedule` field with normal Compose data proposals or trusted
policies; the score can check cross-collection invariants before approval.
Both member collections and the revision/journal commit or roll back in the
same existing SQLite transaction. Existing row identity, writable-field,
view, owned-membership and exact final snapshot checks apply independently
to every member. This is one application's state boundary, not a transaction
across unrelated databases or owners.

Group names must be distinct from existing collection names and reserved
state names; each group contains at least two existing collections and no
collection belongs to multiple groups. Member-list order does not change
identity; the original collection execution order is retained for SQL
constraints. Group structures are part of the mapping fingerprint, so an
existing ungrouped journal cannot silently be reopened as grouped. Enroll a
deliberately separate resource or use the application's own migration policy.
Ungrouped mappings retain their exact existing fingerprint and shape.

`python3 -BS qa/sqlite-grouped-projection.py` exercises an actual normalized
rota over Node and Python: coupled assignment/reservation proposals, deliberate
nonwinner adoption, postcommit process exit, original-key recovery/reversal,
same-revision context drift and invalid grouped shape or SQL constraint
rollback. The installed offline package check also tests grouped TypeScript
field inference and the previous owned membership lifecycle.

### Java application-owned executable storage

The dependency-free [Java 21 storage producer](sdk/java/README.md) lets a JVM
application supply its own read and atomic CAS callbacks over the existing
bounded executable protocol. It is an owner adapter, not a Java Compose
consumer or policy engine. The [synthetic work-order example](examples/java-workorders/README.md)
uses an actual Java-owned local snapshot and journal. Run
`python3 -BS qa/java-owner/package.py` to compile the source and exercise
installed Node and Python consumers through explicit decisions, cross-runtime
original-key recovery after real postpublication child exit, reversal and stale CAS.

### Java typed resident consumer

For existing JVM applications, the source checkout also includes the Java 21
[typed resident client](sdk/java/RESIDENT.md), distinct from the Java storage
owner adapter. It uses the existing trusted Linux supervisor, validates
review/receipt correlation, requires the immutable confirmed display for explicit
approval and re-inspects it before dispatch, and uses original-key recovery for
uncertain operations. No dependency or registry is needed.
The [synthetic repair-slot example](examples/java-resident/README.md) has a
real registered JSON/SQLite lifecycle proof:
`python3 -BS qa/java-resident/lifecycle.py`.

### Group an existing document's fields into one logical draft

Use a grouped document adapter when your application already stores several
related fields at the root of a JSON-compatible CAS document, and you want
one Compose decision to change them together without migrating the stored
document. For example, a dispatch application stores separate `routes`,
`reservations`, and `fleet` fields. An agent can propose a route assignment
and its matching reservations in one draft while scoring against fleet
capacity. The physical document stays flat.

```js
import {
  asyncDocumentSession, asyncGroupedDocumentStore
} from '@swirlcreative/janus/compose'

const storage = asyncGroupedDocumentStore(applicationCAS, {
  group: 'dispatch',
  fields: ['routes', 'reservations']
})
// First enrollment only. Persist session.owner in application storage.
const session = await asyncDocumentSession(storage, {create: true})
const review = await session.compare({
  schema: 'compose.json/1', write: 'dispatch',
  metric: 'served', order: 'max',
  maximum: {overload: 0},
  score: `export default s => ({
    served: s.dispatch.routes.reduce((n, r) => n + (r.truck ? r.load : 0), 0),
    overload: Object.entries(s.dispatch.reservations)
      .reduce((n, [id, load]) => n + Math.max(0, load - s.fleet[id]), 0)
  })`,
  drafts: {cautious: proposedDispatch}
})
// Choose an eligible review index explicitly; persist its request key
// before calling approve. Recover the original key after uncertainty.
```

Here `applicationCAS` is your existing trusted async document read/commit
adapter and `proposedDispatch` contains exactly the two mapped fields.
The returned state and receipts use the logical grouped shape; on adoption
and undo, the adapter flattens both fields into the original application
document and passes state and journal together to the **same underlying CAS**.
Other root fields remain visible as score inputs and participate in stale
state checks. They are not rewritten by a Compose approval. A deliberate
application `update` retains its normal semantics.

For synchronous JS use `groupedDocumentStore` and `documentSession`.
With Python, reopen the original owner without evaluating JavaScript:

```python
from swirlcreative_janus_source.janus_grouped_document import AsyncGroupedDocumentStore
from swirlcreative_janus_source.compose_async_document_client import async_compose_document_client

storage = AsyncGroupedDocumentStore(
    application_cas, group="dispatch", fields=["reservations", "routes"]
)
session = await async_compose_document_client(storage, owner=original_owner)
receipt = await session.recover(review_id, "adopt", approval_key)
```

The synchronous Python counterpart is `GroupedDocumentStore` with
`ComposeDocumentClient`. Field order is irrelevant; the group alias and
field membership are pinned in the underlying stored owner contract. Select
2–64 distinct existing root fields, excluding `revision`, `_janus`, and the
group alias. The alias must be a new writable Compose field. The group must
always contain exactly those fields; their values may be ordinary supported
JSON values. The same declared mapping is required on every reopen.
Enroll this mapping on a new owner, rather than silently remapping an
existing enrolled document. An unwrapped ordinary owner cannot read this
mapped journal as its own contract. This adapter is not a database
transaction implementation or migration tool: the trusted underlying
provider still owns isolation, exact CAS detection and atomic publication.
Existing failure/recovery conventions are unchanged. The asynchronous
session quarantines further writes after a potentially committed failure.

Actual native proof: `python3 -BS qa/grouped-document.py` runs the same
durable flat dispatch document through a separate-process Python storage
producer, Node's executable storage adapter, an independent score oracle,
same-revision drift, explicit nonwinning approval, lost acknowledgement,
original-key receipt recovery, Python reversal, and real stale CAS conflicts
in both runtimes. The offline npm/wheel package proof is
`TSC=/absolute/path/to/tsc python3 -BS qa/grouped-document-package.py`.
