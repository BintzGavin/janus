# Compare policy changes on one draft

By default, Compose runs the current draft, each policy alone and both orders of every pair. You can also define the exact ordered policy sequences to compare. You can inspect the exact proposed result and save one choice. Approval applies that saved result without running the policies again. Each review keeps its input, source, scores and outcome digests. Only explicit approval changes the business draft.

## Choose the application's state boundary

The JavaScript Compose SDK also supports process-lifetime state and an application-owned document transaction. Reuse the same JSON plan, archived policy sources, explicit adoption and keyed recovery with any of these cooperating local state owners:

| API | State and receipts |
|---|---|
| `memorySession(initial)` | A private in-process copy. No persistence or restart recovery. |
| `await session(file,{create:true})` | One dedicated regular JSON file. |
| `sqliteDocumentSession(db,{table,id,create:true})` | One existing application-owned SQLite JSON row, accessed through the caller's idle connection. |
| `documentSession(storage,{create:true})` | Application-supplied isolated read and synchronous atomic compare-and-swap of the combined document and its metadata. |
| `await asyncDocumentSession(storage,{create:true})` | Application-supplied asynchronous read and atomic compare-and-swap of state and receipts. See [the async adapter](ASYNC-DOCUMENT.md). |

For long-lived application-owned document journals, [explicit review compaction](ASYNC-DOCUMENT.md#compacting-a-long-lived-review-journal) can retire old reviews into caller-owned immutable archive storage while preserving current undo and original receipt recovery.

```js
import {memorySession, sqliteDocumentSession} from '@swirlcreative/janus/compose';

const s = memorySession({revision:0, stock:10});
const review = await s.compare('/absolute/path/plan.json');
console.log(review.quotes);
// Explicitly choose an eligible index from this saved review:
const chosenIndex = 1; // replace with a reviewed, eligible index
const applied = s.approve(review.id, chosenIndex, 'my-approval');
console.log(s.recover(review.id, 'adopt', 'my-approval'));
s.close();
```

An initial memory object is copied; read the adopted result via `s.state()`. The memory owner exists for that session only. For the SQLite document, initialize a unique text ID and JSON text body in the application. Enroll once; keep `s.owner` and reopen with the original owner instead of create. This is distinct from the Python relational SQLite Compose profile below.

A custom storage adapter supplies `read()` returning a detached `{state,meta,...identity}` pair and `commit(previous,next)` returning true only if it atomically replaces that exact previous pair with next. The app owns concurrency, persistence and retry semantics; the SDK neither implements nor certifies arbitrary storage. Never return a Promise or publish the state separately from receipts. Use the original owner on reconnect. The reserved `_janus` metadata must not be included inside business state. Use `s.update(draft=>{...; draft.revision++})` for a cooperating application edit; it invalidates decisions tied to the prior state.

[Run the repair queue example](examples/repair-queue) and [qualification](qa/compose-document-backends.mjs). Both the sample and previous file-based starter use exactly the same JSON evaluation engine and evidence pins. On one 64-route repair-scheduling workload, a fresh in-memory review took 19.8 ms median, vs 25.7 ms with a JSON file and 20.4 ms for a SQLite document row. Different durability semantics matter; these timings do not claim a general performance advantage.

Generated policy source can also be compared directly, without temporary files. When an agent already has concrete proposed data, use [named JSON draft alternatives](COMPOSE-INLINE.md#compare-concrete-json-drafts) with the application's trusted score instead of writing policies. See [inline Compose sources](COMPOSE-INLINE.md).

### TypeScript consumers

The ESM package exports declarations for `@swirlcreative/janus/compose`. Declare the application state, metric-name union and (optionally) the writable field to describe the policy contract:

```ts
import { memorySession } from '@swirlcreative/janus/compose';
interface Stock { revision: number; stock: number; site: string }
const s = memorySession<Stock, 'remaining' | 'cost', 'stock'>({
  revision: 0, stock: 10, site: 'warehouse'
});
const review = await s.compare('/absolute/path/plan.json');
const saved = s.evidence(review.id);
const draft: number = saved.variants[1].draft;
if (review.winner !== null) {
  // After explicit operator approval, apply exactly the saved alternative.
  const applied = s.approve(review.id, review.winner, 'operator-approved');
  console.log(applied.state.stock);
}
```

The state type is inferred for ordinary memory sessions. Type parameters declare the caller's expected policy contract, not a compile-time proof of external policy code or archived evidence. Runtime checks remain mandatory. Metrics use safe integers and state must use canonical JSON-compatible values. `DocumentStorage<S,R>` carries the application's CAS read identity in `R` and keeps Janus metadata opaque. The asynchronous counterpart `AsyncDocumentStorage<S,R>` allows awaitable reads/CAS and its `AsyncComposeSession` methods return promises, except the owner property and synchronous close. The update and archive compatibility callbacks remain synchronous regardless of storage. The file, SQLite and custom constructors require either create or the original owner.

Run the installed-package type qualification with `TSC=/path/to/tsc python3 qa/compose-types-package.py`. It compiles the strict NodeNext consumer, checks expected type errors and runs the emitted JavaScript against the package installed offline.

## Recompare a saved policy on a different owner

A source review can retain trusted policy evidence even after the original files disappear. To use it on another application-owned JSON document (memory, file, SQLite row or custom CAS), deliberately recompare the archived policy against the recipient's current state.

```js
// Source owner, before closing its session:
const evidence = source.evidence(review.id);
const expectedPin = review.pin; // retain independently in a trusted channel

// Recipient owner, possibly a different backend:
const fresh = await recipient.compareArchived(evidence, {
  expectedPin,
  compatible: (originalState, recipientState) =>
    recipientApplicationAccepts(originalState, recipientState)
});
console.log(fresh.quotes); // inspect fresh alternatives; no business edit
// Adoption requires a separate, explicit recipient-owner decision:
const receipt = recipient.approve(fresh.id, chosenIndex, 'recipient-approval');
```

The expected pin must come independently from a trusted source. It detects alteration but does not authenticate who supplied the code or authorize its execution. Only deliberately trusted, self-contained deterministic modules are appropriate: this operation executes the saved JavaScript score and policy sources without a sandbox. The archive includes the original business data and may be sensitive. Do not use this as a way to accept arbitrary third-party evidence or share business records.

The recipient must supply a synchronous compatibility predicate checking the actual business contract (schema, units, invariants, field meaning); matching JSON keys alone cannot prove compatibility. The SDK checks that the writable field exists, verifies the full archive pin and exact original replay on the recorded engine/Node runtime, then freshly evaluates the saved policy sources on the recipient's current state. An incompatible state or changed revision fails rather than rewriting it. The resulting saved evidence includes `spec.portable.sourcePin` as provenance; it contains no prior owner, review ID, extension ancestry, or approval receipt. Source approval keys/receipts grant no authority on the recipient. The new review's ID and revision belong to the recipient, and its replay and explicit approval/recovery use ordinary backend semantics. No business mutation, cross-owner atomicity, automatic adoption, or ownership transfer occurs. The archive must be retained separately to independently repeat original-source replay later.

[Native portable-policy qualification](qa/compose-portable.mjs) replays repair scheduling after deleting its source files and compares a different repair population on four backends. The receiving application independently checks units and the shape of job data, and confirms the new schedules, receipt isolation, adoption/reversal, stale rejection, and durable reopen for file/SQLite.

## Consume a saved JSON decision from Python

A native Python application can inspect, adopt, reverse and recover a previously evaluated Node Compose decision on the same cooperating owner and journal. It uses stored evidence and does not execute JavaScript. See [the cross-language saved-decision guide](CROSS-JSON-DECISIONS.md).

## Compare data drafts with native Python application scoring

Use the existing application-owned document client when the application already has its decision logic in Python. It can propose a finite set of alternate values for one writable field and score the current state plus each alternate directly in Python. For example, a repair application comparing different job allocations:

```python
from swirlcreative_janus_source.compose_document_client import ComposeDocumentClient

def propose(state):
    # Return named data-only replacements for the "schedule" field.
    return {
        "small": allocate_subset(state["schedule"]),
        "large": allocate_more(state["schedule"]),
    }

def score(state):
    return {"coverage": served_jobs(state["schedule"]),
            "overtime": overtime_hours(state["schedule"])}

with ComposeDocumentClient(storage, owner=original_owner) as session:
    review = session.compare_drafts(
        "schedule", propose, score,
        metric="coverage", order="max",
        maximum={"overtime": 4}, policy_id="repair-scheduler/v1",
    )
    # Inspect the stored evidence and select an eligible index explicitly.
    # receipt = session.approve(review["id"], chosen_index, approval_key)
```

The caller supplies `allocate_subset`, `allocate_more`, `served_jobs`, and `overtime_hours` using its own trusted synchronous application logic. The client obtains one exact storage snapshot, calls the proposer once on a copy and freezes all draft values before scoring independently copied states. The score returns named safe-integer metrics. The current row is not an eligible change, constraints exclude violating alternatives, and ties retain declared order. The application owns score meaning, callback purity and side effects; the framework does not sandbox callbacks.

The stored evidence kind is `compose.native-python-drafts/1`. It records the original state, ordered data-only alternatives, metrics, eligibility and policy identity, then publishes through existing exact owner CAS. The caller-supplied policy identifier is provenance, not authentication of Python code. Node and Python on the same cooperating owner/journal can inspect and explicitly select/recover/reverse the recorded alternatives; Node can preview changes and compare recorded metrics. The archive contains no JavaScript policy or scoring source. JavaScript replay, extension and re-evaluation on a different owner via compareArchived are unavailable for this evidence kind; create a fresh review with the trusted application callback instead. Existing JS-evaluated archives remain replayable with their recorded engine. An awaitable Python document client also exposes `await session.compare_drafts(...)` using synchronous application callbacks and its existing awaitable storage adapter.

The actual reciprocal fixture is `qa/python-native-drafts.py`. See [cross-runtime evidence](CROSS-JSON-DECISIONS.md) for owner and recovery boundaries.

## Compare inline source from the CLI

Use `janus compose compare PROJECT --stdin` or `janus compose extend PROJECT ID INDEX --stdin` to supply trusted inline source JSON without a temporary plan file. The JSON project must already be enrolled; decisions still require separate approval. See [CLI stdin input](COMPOSE-STDIN.md).

## First use

For a source checkout, first set `J` to the absolute path to `sdk/janus` from the clone root and create a scratch directory. For an installed release kit, set `J` to the absolute path to `local/current/janus`. All examples below use that launcher. Each creates a **new** folder with editable source files, a local application, its project descriptor and a first review. No network or external action is involved.

```sh
"$J" compose start json home
"$J" compose start sqlite repairs
```

The JSON exercise schedules five household loads. Bill is in hundredths of a cent and peak is the largest hourly import in Wh. The SQLite exercise schedules 24 repairs. Lower cost wins and overtime must stay at or below 90 minutes. Edit the policy files in the new directory and run `compare` again.

The compact table uses zero-based indices. The delta is relative to row 0. The maximums apply to the named columns. Status identifies unchanged, eligible or rejected changes. A number in `sameAs` points to the first identical draft, even when different strategies produced it. Equal scores alone do not make drafts identical. Winner ranks eligible changes. Keeping the current state is always an option.

Copy the **id** from the home review into ID. The separate **pin** identifies the evidence. Inspect branch 6, which favors lower imports over the cheapest schedule.

```sh
j="$J"
p=home/project.json
ID=replace_with_home_review_id
"$j" compose diff "$p" "$ID" 6
"$j" compose replay "$p" "$ID"
```

Only if you choose that draft, issue the approval with a fresh request key.

```sh
"$j" compose approve "$p" "$ID" 6 choose-1
```

If the reply is uncertain, stop writing. Look up the original request on the original owner. If no confirmed receipt matches, preserve the data and reconcile application state and history. Never resend a mutation automatically.

```sh
"$j" compose recover "$p" "$ID" adopt choose-1
"$j" compose history "$p"
```

A separate reversal takes a new key and the approval key. A later business change prevents it. Undo restores the earlier draft, advances the revision and links the reversal to the first receipt.

```sh
"$j" compose undo "$p" "$ID" withdraw-1 choose-1
"$j" compose recover "$p" "$ID" undo withdraw-1 --full
```

Use `compare PROJECT` for a new review. The previous review supplies results only for matching state, revision, rules, runtime and relevant sources. Use `--fresh` to recalculate. A new review supersedes pending choices. Add `--full` for complete quotes or receipts. `export PROJECT ID` includes sensitive code and input data. Replay uses saved source. All sources must be trusted.

## Bring a local application

Use a private backup or disposable copy first. The application owner authorizes schema additions, review retention and each business change. Start from the editable plan and module examples above. Use a separate descriptor for each store. Below, replace the paths with those for your own JSON draft or substitute sqlite and the corresponding database and plan.

```sh
"$j" compose preview json draft.json plan.json
"$j" compose init json draft.json plan.json draft.project.json
"$j" compose compare draft.project.json
```

Preview reads the application without enrollment or business writes. Init authorizes one enrollment and creates a descriptor. Save the owner independently. The descriptor pins the provider and owner and uses absolute paths. Enrollment and descriptor creation are separate writes. On interruption inspect the original files, preserve partial records and use the original trusted owner to reconnect. `attach STORE FILE PLAN NEW_PROJECT EXPECTED_OWNER` checks an already enrolled Compose document or database and writes only a new descriptor. It does not convert arbitrary Janus projects or translate between providers.

| Profile | Required application boundary |
|---|---|
| json | One dedicated regular file, nonnegative integer revision, one writable JSON field, simple objects with printable ASCII keys, arrays, well-formed strings, safe integers and null or booleans. Enrollment adds _janus metadata and a persistent adjacent lock. All writers preserve metadata, share the lock and atomically replace the document. |
| sqlite | One local SQLite database in delete journal mode with synchronous FULL, an epoch table with id 1 and a nonnegative revision, and declared plain tables with integer key first. Use simple lowercase names and null, text or integer values. No triggers, references, external indexes, generated columns or dependencies on update order. Enrollment adds janus_ and trial_ tables. |

All cooperating business writers increment the revision once in the same commit. Use one owner and serial operations. No arbitrary process or database capture. These local sessions do not use Peer, Pipe, LevelDB, network listeners, native clients or a separate wheel.

### Declare policies

* JSON plans use `compose.json/1`. Specify write, score, metric, order, optional maximum and a policies object mapping names to module paths. Each self-contained ES module exports a default synchronous function. A policy takes frozen state and a measure function and returns a replacement value for the writable field. Scoring returns named integer metrics. Invalid business data should throw.
* SQLite plans use `{"schema":"compose.sqlite/1","app":"app.py","policies":["a.py","b.py"]}`. The application declares tables, write, metric, order and optional maximum. Its score(db) returns integer metrics and a boolean ok. Each policy supplies run(db,app) on the isolated in-memory copy. The saved diff can change only declared writable tables. Keep the trusted app module fixed and available. Only the starter generator needs a seed function.

Use one to six policies. Each path gets a fresh draft.

### Compare a chosen sequence of policies

In either plan format, add an optional `routes` array. Each route is an ordered array of declared policy names (for SQLite, the source filenames without `.py`). This replaces the default single-policy and pairwise enumeration, not the current-state baseline.

```json
"routes": [
  ["receive", "reserve", "dispatch"],
  ["reserve", "dispatch", "receive"],
  ["receive", "reserve", "dispatch", "receive", "reserve", "dispatch"]
]
```

This example compares different orderings and two passes through a warehouse workflow. Route row 0 is always the current state. Further rows follow the listed order. Each candidate begins from the same revision. Later stages see the previous stage's changes, but no other candidate's changes. Repeating a policy in a single path is allowed. Use 1–64 distinct nonempty routes of up to 12 stages, within the existing evidence and input size limits. A plan without `routes` retains normal pairwise behavior. A saved review retains its exact ordered routes and sources; approval uses that saved outcome, even if the file on disk has changed. Revising one policy invalidates only cached routes that use that source, when the state and other replay identity are unchanged. Current and reordered matching routes can be reused.

From the Python SDK pass routes directly: `s.compare(files, routes=[["receive", "reserve", "dispatch"]])`. Node reads the routes from the plan. Run `python3 -BS qa/compose-routes.py` for two real disposable providers and independent outcome checks. With a trusted earlier source checkout, pass its root as the optional argument to test replay from that exact prior engine.

Order is min or max. Store deterministic rules with no mutable dependencies, external imports beyond a fixed runtime, clocks or side effects. Programs execute with the user's permissions. The session cannot isolate untrusted code or reverse outside effects. JSON allows 240,000 encoded input bytes per review, including embedded evidence. Other provider limits apply. SQLite allows 8 MiB per evidence bundle. Its evidence write precedes review creation and may leave an unattached record after interruption. History grows without automatic pruning.

## Extend a saved candidate without adopting it

Explore the consequences of a promising branch before committing any of its changes. Save a normal comparison and pick a non-current route by its review ID and index. Write an array of one to 63 distinct, nonempty suffix routes using policy names from that saved comparison:

```json
[
  ["dispatch"],
  ["receive", "dispatch"],
  ["reserve", "dispatch"]
]
```

Then compare the selected branch and its extensions:

```sh
janus compose extend project.json REVIEW_ID INDEX suffixes.json
```

Row 0 remains the original live state. Row 1 is the exact selected candidate. The following rows append each suffix to its saved route, up to the existing 12-stage limit. Janus reads the frozen policy and score sources from the archived comparison, not their current disk versions, replays from the original base and checks that the selected candidate still matches its saved outcome. The new evidence records the parent review ID, evidence pin and index; another extension can use that new review. The original plan and policy files need not remain on disk. SQLite still requires its pinned application module to be available. JSON preserves the saved prefix-reuse setting; Python SDK callers may explicitly choose SQLite worker count.

No intermediate route is adopted. To commit, approve an index from the new review. The ordinary revision and state checks apply; adoption changes the live business state once using the complete selected delta, and reversal restores its original fields. An intervening live edit, even at an unchanged revision, prevents further extension of the older base. To test a newly authored policy against that same saved branch, use an object instead of the array:

```json
{
  "routes": [["dispatch"], ["replenish"], ["replenish", "reserve"]],
  "policies": {"replenish": "replenish.mjs"}
}
```

For a SQLite project, the path should point to a Python policy implementing the usual `run(db, app)` function. The CLI resolves paths relative to the suffix JSON file; SDK calls resolve supplied file paths normally. Use one to six new distinct names per extension, with at most 24 total archived names. Each new name must appear in a suffix. Janus archives the new policy's exact source alongside the original frozen programs. A new name cannot replace an existing one, and the original score, base and policy implementations remain frozen. The extended review is replayable even if the new source file later changes or disappears.

Python: `s.extend(review_id, index, suffixes, workers=4)` (omit workers for serial evaluation). JavaScript: `await s.extend(reviewId, index, suffixes)`. Run `python3 -BS qa/compose-extend.py` and `python3 -BS qa/compose-new-policy.py` for both real persisted providers, or pass a trusted earlier checkout to verify compatibility with its archived comparison.

## Compare tradeoffs from a saved review

You can find the nondominated candidates without executing any policy again. Give the stored metric names and their preferred directions in a JSON file, for example:

```json
{"bill":"min","peak":"min"}
```

```sh
janus compose frontier project.json REVIEW_ID objectives.json
```

The response lists the original review ID, evidence pin, base revision and every candidate's chosen metrics. A candidate dominates another if it is at least as good on every chosen metric and strictly better on at least one. `frontier` contains the original indices of those not dominated; equal metric tuples remain visible as separate choices. Each row includes a status, whether it was an eligible choice in the original review, and the first dominating candidate index if one exists. A feasible current-state row may compete and appear on the frontier, but it is never adoptable. Candidates failing the original limits or application gates, and other unchanged candidates, are excluded.

The operation accepts one to eight recorded integer metrics, with direction `min` or `max`. It reads the original archived evidence, so it works after policy files change or disappear (SQLite still uses the pinned app module). It does not re-run a policy, recompute a score, create a review, alter the old constraints or approve a candidate. A past review remains readable even after live state changes; any actual adoption still uses the normal stale-state checks. The frontier is a decision aid, not a new permission or a weighted optimization score.

Python: `s.frontier(review_id, objectives)`. JavaScript: `s.frontier(reviewId, objectives)`. The independent native stock application in `qa/compose-frontier.py` exercises both persisted providers and genuine tradeoffs, plus excluded and tied candidates.

## Share common prefixes in pure JSON routes

For trusted JSON policies whose only state is the supplied frozen draft, set `"prefixReuse": true` in the plan. Each route still starts from the same base revision and produces the same saved draft, score and eligibility. Within that comparison, a prefix of policy names shared by several routes executes once; later routes start from its immutable intermediate draft instead of repeating those steps. Distinct orderings are never collapsed merely because their scores match.

For example, `["receive", "reserve", "dispatch"]` and `["receive", "reserve", "reassign"]` share the first two stages. The result includes optional `execution` counters for actual policy steps, skipped prefix steps, skipped complete-route steps from an earlier matching review, and cached encoded draft bytes. The counters are outside replay evidence. The prefix cache is scoped to one evaluation and capped at 4 MiB of encoded intermediate drafts; if a prefix cannot fit, the engine computes it normally. This cap is not a total process memory limit or the persistent evidence size limit.

Use this only for deterministic, state-only policies and scoring: no module-global mutations, hidden inputs, clocks or externally visible effects. Without the flag, evaluation follows the original route-by-route execution. Set it to false to measure the ordinary path. SQLite rejects this option; its application module and connection semantics have not been qualified for shared intermediate state. Earlier pairwise and explicit-route JSON review evidence remains replayable on the same Node version.

Actual source checks: `node qa/compose-prefix.mjs` compares complete drafts, metrics, eligibility and order, and `python3 -BS qa/compose-prefix-cli.py` runs persisted JSON preview, selection and reversal. Supply the earlier trusted checkout as an argument for an actual prior-engine comparison.

On the observed Node 24.24.0 host, the existing energy scheduling application with 64 seven-stage routes sharing prefixes ran 448 policy stages normally and 100 with prefix reuse. Median in-process evaluation over five alternating runs was approximately 160 ms versus 40 ms. A 25-route cohort fell from 150 to 40 stages (52 ms versus 14 ms); a six-route cohort from 13 to 7 (6.9 ms versus 4.9 ms). All outcomes matched. These are source-level evaluation timings, not end-to-end adoption, all workloads, or a security sandbox.

### Revisit an earlier review in JavaScript

When alternating different sets of routes on unchanged state, retain the
review ID from an earlier comparison and explicitly request it as the
reuse input to a new review:

```js
const first = await session.compare(planA)
await session.compare(planB)
const revisit = await session.compare(planA, {reuseReview: first.id})
```

The default still considers only the latest review; `reuse:false` still
disables reuse. `reuseReview` must be a valid review ID from the original
owner's current journal and cannot be combined with `reuse:false`.
Unknown or damaged evidence rejects the comparison without publication.
The normal comparison engine checks the exact frozen state, engine,
score/metric/limits and each route's policy source; mismatches execute
normally instead of reusing stale candidates. One selected saved review
and the current view are read from the same isolated storage pair, with
the original fresh view and CAS at publication. No automatic choice is
made. The new review is a fresh explicit decision with a new ID; this
option carries no old approval or receipt, makes no state change during
comparison, and preserves ordinary original-owner recovery and reversal.
Available on synchronous-storage and awaitable JavaScript Compose
sessions, including worker evaluation; not a portable cross-owner cache
or a journal-retention mechanism.

### Preview only the changes in a selected saved alternative

To inspect the archived result before making a decision, use the same JavaScript Compose session:

```js
const review = await session.compare(plan)
const preview = await session.previewChanges(review.id, 1, {
  maxChanges: 24, maxValueBytes: 256
})
console.log(preview)
```

The preview reads one verified saved review and returns its ID, pin, original revision, status, selected index and strategy, archived eligibility, writable field, canonical before/after SHA-256 and a bounded list of structural changes. No policy is replayed, no application or journal is written, and no approval is given. These are archived changes, not a verification that live state is still current or that an approval will succeed. Ordinary explicit approval and original-owner recovery remain unchanged.

Paths are JSON Pointers relative to the writable field, with `~0` and `~1` escaping tilde and slash; the empty pointer denotes the whole field. Object keys are traversed in sorted order and equal-length arrays by position, not inferred row identity. A changed array length is one replacement of that subtree. Added and removed subtrees are single changes. Each side is absent, an owned inline JSON value, or a summary with canonical byte count and SHA-256. A path over 512 UTF-8 bytes is represented by null, its byte count and SHA-256 of the full pointer. It is not a usable shortened path.

The default is 24 changes and 256 canonical bytes per inline side. Set 1–128 changes and 0–1,024 bytes per side. `changesTruncated` means at least one further change was omitted; `summarizedValues` and `summarizedPaths` count omitted detail in returned entries. `complete` is true only when none of those conditions apply. A summarized value cannot be reconstructed from its hash. Use full `evidence(id)` if you need the complete frozen archive. The preview bounds the returned detail, not underlying journal read size, engine/check time or authorization. It applies to existing synchronous and awaitable JavaScript Compose sessions.

The two independent SQLite document applications in
`node qa/compose-preview-changes.mjs` returned 21,965 vs 1,477 serialized JSON
bytes (supplier reorder) and 22,222 vs 1,105 bytes (facility maintenance)
for full archived evidence versus the selected preview. These are measured
response sizes, not token counts, network traffic or guaranteed speed.
Median local lookup times were roughly tied. The full archive remains
available and verified before previewing.

### Avoid repeated quote publication work in local JavaScript Compose

For trusted identity-view local Compose document or memory sessions, the
experimental `JANUS_EXPERIMENTAL_COMPOSE_BATCH_QUOTES=1` process environment
setting checks the freshly loaded transaction state once, then publishes
the already computed quotes in their original order. Set it before running
Node; unset it to use the original path. It does not cache the state or
skip the revision/pin check. Generic application providers retain their
ordinary isolated quote callbacks, and a later keyed approval still checks
the selected quote, state and compare-and-swap boundary as before.

This profile changes neither review data nor ownership, eligibility, policy
execution or receipt/recovery semantics. It is most useful when a plan has
many alternatives or a large application state. It has not been generalized
to unrelated providers or native/Python clients.

On one ordinary Node 24.24.0 Linux host, two independent applications with
63 variants, deterministic reused policy results and real SQLite document
stores measured median warm comparison times of 92.37 vs 26.81 ms
(maintenance work orders) and 83.95 vs 25.29 ms (inventory dispatch), over
seven alternating pairs with the offline-installed source package. Separate
instrumented controls measured quote-state digests 63 to 1 and full-state
clones 69 to 6 for both applications. Same comparison pins, all drafts,
metrics, eligibility and winners matched, with unchanged stale-state, CAS
and recovery outcomes. These are scoped workloads, not a universal
throughput or memory claim. Run `node qa/compose-quote-batch.mjs` from source
for the actual replay, and use `node qa/compose-quote-batch.mjs ./sdk --counts` for instrumentation only.

## Run independent SQLite routes concurrently

For trusted deterministic SQLite policies, add `"workers": 4` to a SQLite plan, or call `s.compare(files, routes=routes, workers=4)` from Python. The allowed range is one to eight. Omit the setting for ordinary serial evaluation. Each pending route gets an independent private in-memory database and freshly loaded application module as before; the pool starts clean Python processes instead of forking the application database connection. Existing whole-route reuse still applies. This is across-route concurrency, not shared intermediate SQLite state.

Each comparison preserves the original ordered outcomes and exact evidence pin; worker scheduling is not part of replay evidence. The optional `execution` result reports the requested worker limit, the number of distinct processes actually used (zero when every route is reused), and how many routes were executed or reused. The CLI waits until all requested results are available before saving a comparison. A failed child prevents the comparison from being recorded; it does not authorize a retry or a live application write. The source CLI rejects workers for JSON plans.

Process startup, serialization and extra memory can be more expensive than serial execution. Serial remains the default; choose a worker count suitable for the host. This does not sandbox policy code, bound execution time or memory, or provide cross-process isolation for external effects. Use deterministic policies whose inputs and outputs are limited to the supplied in-memory database and application module. In an SDK program, use a normal executable Python file with an `if __name__ == "__main__":` entry guard for multiprocessing; the source CLI already does so.

The checked-in `python3 -BS qa/compose-parallel.py` exercises an actual persistent stock app with 64 routes plus current, all four tested worker limits, identical replay pins, adoption, keyed recovery and undo, invalid limits, child exception and abrupt exit. The independent SQL inventory example uses 3,000 rows and 25 routes; on the observed Python 3.12.16 Linux host, a 30-row join window was slower with four workers (525 ms serial vs 582 ms), whereas a 240-row window improved 2,649 ms to 1,446 ms. Both compare identical pins and scores over three alternating complete CLI runs. These are measured workload-specific timings, not a general speed guarantee.

## Use the SDK from source or an installed slot

For Node, import the module from the selected slot. In a source checkout, substitute the absolute path to `sdk/janus_compose.mjs` for the installed import below. Keep a session while issuing serial calls. The CLI launches Node for each JSON operation.

```js
import {session} from './local/current/janus_compose.mjs'
const s = await session(file, {owner})
try {
  const review = await s.compare(plan)
  console.log(review.id, review.quotes)
} finally { s.close() }
```

For Python use an isolated interpreter with the selected slot first on the import path. In a source checkout, substitute the absolute path to the `sdk` directory. Supply an idle dedicated application connection with default transaction control.

```python
import sys
sys.path.insert(0, "local/current")
from janus_compose import Session
s = Session(db, "app.py", owner=owner)
try:
    review = s.compare(["a.py", "b.py"], reuse=previous_id)
    print(review["id"], review["quotes"])
finally:
    s.close()
```

Use None for previous_id on the first Python comparison. Both sessions expose evidence(id), history(), state(), approve(id,index,key), recover(id,action,key) and undo(id,new_key,approval_key). For exact replay use `await s.replay(id)` in Node or `s.evidence(id,rerun=True)` in Python. Keep the original runtime and source set. Approval and reversal receipts belong to the application owner.

## Backup and software changes

Stop writers and reconcile outstanding requests. Keep the complete application database or JSON file with all metadata, project descriptor, owner record, plan, app and policy files together in a protected backup. Use the application's consistent backup procedure. The registered-project backup command does not cover Compose. Preserve the lock inode while an owner is active.

Historical private RC14 kit rollback: RC13 has no integrated Compose command. Pause Compose activity during software rollback. Return to the verified RC14 slot or reinstall that exact candidate, check the original owner and recover by key before continuing. Uninstall moves software only. It never retires the application's review history, rolls back drafts or removes metadata.

## Compare a policy across multiple workload scenarios

Use a standalone asynchronous JS Compose API to compare the same trusted
policy plan against deliberately supplied, detached application states:

```js
import { compareScenarios } from '@swirlcreative/janus/compose'

const report = await compareScenarios(plan, [
  { id: 'normal', state: normalQueue },
  { id: 'surge', state: surgeQueue },
])
console.log(report.rows)
```

It snapshots trusted file or inline score/policy sources once, then evaluates
the same ordered routes and metrics on every canonical JSON case using the
existing evaluator. It returns standard case-specific evidence bundles and
pins, a plan pin, a report pin and a route-by-case matrix. Each case compares
its current-state baseline separately. Changed, eligible and feasible are
distinct; better/equal/worse use the plan's selected metric and order.

A route marked `improvesWithoutRegression` meets all declared limits across
the supplied cases, improves the selected metric in at least one case and
worsens it in none. This is a diagnostic, not an aggregate score or approval.
An unchanged branch may be feasible but is not individually eligible. There
is no automatic winner, owner registration, journal write or business
mutation by this API. Trusted deterministic policy code still executes with
the application's permissions; this is not a sandbox or execution deadline.

Use 1–16 unique case IDs, with a combined 512 KiB encoded state budget,
240,000-byte ordinary review input limit per case and 4 MiB encoded report
budget. A case bundle/pin matches an ordinary fresh comparison on that
exact case. If you want to explore one retained case against a live owner,
use the existing portable comparison mechanism:

```js
const selectedCase = report.cases[0]
const review = await live.compareArchived(selectedCase.evidence, {
  expectedPin: selectedCase.pin,
  compatible: sameApplicationContract,
})
```

This freshly evaluates against the live owner's actual current state.
Inspect the new review and explicitly choose a route with a new durable
request key. Scenario evidence does not transfer authority, prior review IDs
or approval keys. Recover and reverse through the original owner as usual.
The report may contain business state and source, so retain it privately.

Run `node qa/compose-scenarios.mjs` for four ordinary repair-queue cases,
independent scanner and ordinary-review evidence checks, one-time source
snapshot behavior, and a fresh changed SQLite owner's explicit adoption,
keyed recovery, reversal and unrelated-row preservation. This API is JS/TS
Compose source. The Python relational counterpart below uses the same pattern
with its native SQLite evidence format.

### Python relational workload cases

Use the optional SQLite scenario comparison to evaluate the same trusted
Python policies on different workload snapshots before choosing what to
test against a live owner.

```python
from janus_compose import compare_scenarios, scenario_plan_pin

report = compare_scenarios(
    "app.py", ["urgent.py", "balanced.py"],
    [("normal", normal_db), ("surge", surge_db)],
    pairs=False, routes=[["urgent"], ["balanced"]],
)
print(report["rows"])
```

With the installed wheel, import from
`swirlcreative_janus_source.janus_compose`. Each database is a caller-owned
idle SQLite connection using default legacy transaction control with
`PRAGMA query_only=ON` already set. Prefer dedicated read-only connections.
The SDK reads only the existing declared plain tables and epoch in separate
ordinary read transactions, requires identical declared SQL and column schemas,
and leaves the connections open and untouched. This is not a simultaneous
distributed snapshot or a copy of whole database files. Matching schemas alone
cannot establish matching business units or invariants: use cases from the
same trusted application contract.

The plan and routes are captured once. Each case uses the existing relational
evaluator and yields ordinary evidence, pin and quotes. The matrix compares
each route with that case's own current baseline: `feasible` means the
application score and limits pass, `eligible` means ordinary adoption
eligibility, and `changedRows` counts changed rows in the patch.
`constraintViolations` reports numeric limits; a case can also be infeasible
because its application-specific score gate fails.

Use 1–16 unique case IDs, up to 8 MiB encoded declared state, an 8 MiB evidence
limit per case and a 32 MiB encoded report limit. These are encoded data limits,
not a runtime or memory sandbox. Trusted ordinary Python policies may execute
with application permissions; there is no automatic winner or approval.

Before choosing a live action, obtain a fresh actual owner review:

```python
review = session.compare(["urgent.py", "balanced.py"], pairs=False,
                         routes=[["urgent"], ["balanced"]])
assert scenario_plan_pin(session.evidence(review["id"])) == report["planPin"]
```

Then inspect the fresh live quotes and explicitly select a route with a new
request key. The plan pin identifies the frozen source/route contract; it
does not authenticate arbitrary evidence or carry approval authority. If the
plan has changed, obtain a new decision. Use ordinary recovery and undo on
the original owner as usual. Retain reports privately because they contain
business state and source.

Run `python3 -BS qa/compose-scenarios.py` for the native source qualification;
for an installed wheel, use
`JANUS_PYTHON_PACKAGE=swirlcreative_janus_source python -B qa/compose-scenarios.py`.
The existing Python relational session API and JS/TS scenario behavior are
unchanged.

## Async Python comparisons

For an asyncio application using relational SQLite Compose, `await session.compare_async(files, routes=routes, timeout_s=30)` evaluates the frozen alternatives in one clean child process. The connection stays on its original owner thread. Capturing state, reading saved evidence, encoding/decoding bounded messages, and recording a fresh review still happen on the caller thread; this is not an async SQLite driver. An independent state change invalidates the review. A timeout, cancellation or child failure ends the comparison without recording a review, and there is no automatic retry or adoption. Optional `reuse=review_id` retains the ordinary exact evidence reuse behavior. The ordinary synchronous `compare(..., workers=4)` remains available for parallel route throughput; this separate async mode intentionally uses one child to make cancellation/reaping straightforward. Four active comparisons per loaded SDK module, 16 MiB request, 8 MiB evidence (+16 KiB response envelope), 0.01–120 seconds deadline. Trusted deterministic local policy code only; no descendant process cancellation or arbitrary-code sandbox. Approve and recover explicitly using the same Session API. Run `python3 -BS qa/compose-async-python-evaluation.py` on source and same script `--installed` in clean installed environment.
