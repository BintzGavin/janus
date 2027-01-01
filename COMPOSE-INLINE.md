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
