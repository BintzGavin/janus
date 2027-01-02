# Compare generated policy sources directly

JavaScript Compose sessions can compare available, trusted policy source without writing a plan or temporary modules. Pass a plan object to `compare`; a string continues to mean an existing plan filename. The direct object's `score` and `policies` values are complete JavaScript module **source text** rather than filenames, module identifiers, callbacks, or source fragments.

```js
import { memorySession } from '@swirlcreative/janus/compose';

const s = memorySession({ revision: 0, inventory: { stock: 12 } });
const plan = {
  schema: 'compose.json/1',
  write: 'inventory',
  metric: 'remaining',
  order: 'max',
  score: 'export default s => ({remaining: s.inventory.stock})',
  policies: {
    restock: 'export default s => ({stock: s.inventory.stock + 4})',
    reserve: 'export default s => ({stock: Math.max(0, s.inventory.stock - 2)})'
  }
};
const review = await s.compare(plan);
// Inspect review.quotes or s.evidence(review.id). No business change yet.
// Separately authorize an eligible saved choice before calling approve.
s.close();
```

The same overload works with file, SQLite document, application-supplied synchronous CAS, and asynchronous document sessions. For asynchronous sessions, await evidence, approval, recovery, reversal, and other session operations as before. The direct plan uses the usual complete `schema`, `write`, `metric`, `order`, score and policy contract, and the optional integer `maximum`, explicit `routes`, and boolean `prefixReuse` fields. Policy names retain their declaration order, including the default single/pairwise order. Direct input is copied for evaluation; the caller can keep editing it without freezing or modifying the submitted review.

One edited source can be used for a new review on the same live state: call `compare` with a new plan object and preserve other source strings. Existing whole-route reuse rules apply only to matching state, policy sources, and replay identity.

For TypeScript, declare the expected metric names and writable field with `InlinePlan<Metric,Field>` (or contextual inference from a typed session). This checks the shape of the input but cannot verify source text; runtime contract checks still apply.

```ts
import { memorySession } from '@swirlcreative/janus/compose';
import type { InlinePlan } from '@swirlcreative/janus/compose';

interface Stock { revision: number; inventory: { stock: number } }
const s = memorySession<Stock, 'remaining', 'inventory'>({revision:0, inventory:{stock:12}});
const plan: InlinePlan<'remaining', 'inventory'> = {
  schema:'compose.json/1', write:'inventory', metric:'remaining', order:'max',
  score:'export default s => ({remaining:s.inventory.stock})',
  policies:{restock:'export default s => ({stock:s.inventory.stock+4})'}
};
const review = await s.compare(plan);
```

## Compare concrete JSON drafts

If an application already has proposed replacement values, it does not need to
write executable policies to compare those alternatives. Supply named complete
JSON-compatible values in `drafts` instead of `policies`. An agent can propose
only the data; the application chooses the trusted scoring module, existing
write field, metric, order and limits.

```js
import { memorySession } from '@swirlcreative/janus/compose';
const s = memorySession({revision:0, inventory:{stock:12}});
const review = await s.compare({
  schema: 'compose.json/1', write: 'inventory',
  metric: 'remaining', order: 'max',
  score: 'export default s => ({remaining:s.inventory.stock})',
  drafts: { careful: {stock:16}, larger: {stock:20} }
});
console.log(review.quotes);
// Inspect the exact saved alternatives and quotes before separate approval.
s.close();
```

The session compares the current value and each of 1–6 named alternatives once,
in declaration order. There are no ordered compositions of absolute drafts.
The keys use the existing policy-name rules; values are whole replacements of the
one writable field, not patches. Use ordinary canonical JSON values and safe
integers. Caller's data is snapshotted before an asynchronous storage read.
`drafts` cannot be combined with `policies`, `routes` or `prefixReuse`. This is
an inline-plan option, including CLI stdin; legacy filename plans are unchanged.

Because the evaluator already archives complete policy source and outcome, the
input layer serializes each candidate as inert JSON inside a fixed deterministic
module. No user-provided draft text is interpreted as JavaScript syntax. The
engine, saved evidence format and old replay identity are unchanged. The score
module is still executable trusted application code, not sandboxed. Do not let
an untrusted agent choose that score or supply arbitrary executable policies.
The application's existing state/metadata CAS and explicit approval, recovery
and reversal semantics apply. Detached scenario comparisons and optional workers
use the same absolute candidate values, not adaptive policies. If you later use
the existing archived branch extension, that is a separate trusted policy
operation, not a data-only proposal. A change in the live state still requires a fresh
comparison; no implicit adoption or change in storage authority.

For TypeScript use `DraftPlan<Metric, Field, FieldValue>`; a typed session
checks the proposed values against its declared writable field type. Runtime
checks remain authoritative.

Run `python3 -BS qa/compose-drafts.py /absolute/path/to/prior/sdk/janus` for a
real normalized inventory application, exact scope and feasibility metrics,
actual cross-process commit-then-exit and original-key recovery/reversal,
same-revision drift, and older CLI replay and adoption. The synthetic example
has three concrete alternatives and one application score; the direct plan
serialized to 482 bytes, versus 809 bytes for the equivalent explicitly
encoded source plan. Those are fixture-specific input sizes, not runtime or
model-token performance claims.

## Extend an archived branch with new source

An already saved comparison can be extended with another trusted source without writing it to disk:

```js
const extension = await s.extend(reviewId, selectedIndex, {
  routes: [['balance']],
  policySources: {
    balance: 'export default s => ({stock: Math.min(s.inventory.stock, 20)})'
  }
});
```

Use `policySources` for direct source. The existing suffix-array form and the existing `{routes, policies: {name: filePath}}` form keep their old meanings. Do not combine `policies` and `policySources`. The extension preserves the exact archived ancestor pin, selected route and source, adds the declared new source, and evaluates the candidate and its suffixes against the same unmodified live base. Source text is retained in evidence; neither extension nor comparison approves a result.

## Compatibility and boundary

There is no new evidence schema or evaluator. Identical direct and file plans, with identical declaration/route order, state, runtime and exact module text, produce identical canonical evidence and pins. The evaluator file remains byte-identical. An existing file-generated review can reopen, replay and extend through the direct API; a prior compatible controller can reopen and replay the resulting direct-source review. Review IDs remain separate decisions owned by their own session. Compare/extend still require trusted deterministic, self-contained JavaScript modules; this interface does not sandbox generated code, grant execution authority, or make arbitrary code safe. Normal storage and receipt writes are unchanged.

Run `node qa/compose-inline.mjs [previous-source-directory]`. The independent fulfillment oracle checks file/direct parity, source edits and route reuse, direct extension, caller-input isolation, explicit approval/reversal, and invalid-input refusal across five storage models. With an exact previous source checkout, it also exercises genuine old stored-review replay and old/new extension/receipt interoperability. The fixture writes five baseline plan/module files (1,350 bytes) and one extension source file (296 bytes); direct input writes zero plan/module files and works after source deletion. This counts actual file writes for the fixture, not token savings, total runtime memory, network payload, or storage-journal writes. The test reports serialized direct-object bytes separately.

## Run a comparison off the Node.js event loop

For a compute-heavy, trusted policy, use a worker thread to keep the main
Node.js event loop responsive. The default remains inline execution.

```js
const review = await s.compare(plan, { worker: true, timeoutMs: 30_000 });
```

The worker receives detached comparison inputs only. It cannot write through
the application's storage provider or approve a proposal. The session checks
the state and evidence as usual before it publishes the review. The parent schedules a best-effort deadline for evaluation. It does not
apply to source loading, storage operations, or a whole scenario batch.

For independent scenarios, evaluate up to four concurrently:

```js
const report = await compareScenarios(plan, cases, { workers: 2, timeoutMs: 30_000 });
```

Scenario ordering and evidence pins are the same as inline execution. The
worker budget is at most four active worker threads per SDK module instance
and a deadline from 1 to 120,000 milliseconds per evaluation. Set
`workers: 0` to use inline execution. Use one to four workers for costly
independent cases; for tiny comparisons, startup and copying can cost more
than running inline. These workers execute trusted deterministic policy
source with application privileges. They are not a security sandbox or a
hard memory quota.
