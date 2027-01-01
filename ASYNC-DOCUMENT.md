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

## Verified example and limits

`node qa/compose-async-worker.mjs` uses an actual worker-thread SQLite connection with normalized repair-job and tenant tables, plus an application-owned decision journal. The worker commits the exact projected job schedule and its journal in one SQL transaction. A separate database connection races with decisions, including an edit that omits the revision increment. The native test checks the independent scheduling outcomes, matching memory evidence, stale-state refusal, exact receipts and recovery when the worker exits after SQL COMMIT, reversal, uncertain enrollment, and unchanged other-tenant rows.

This is a generic **adapter contract** and a qualified local SQLite example. It does not include a PostgreSQL, Redis or other database-server driver, authenticate a remote database or policy archive, provide distributed atomicity across independent resources, or reverse external effects. The application's driver and transaction implementation determine consistency, durability, timeouts and identity. History is still retained within the document metadata and subject to the existing evidence-size limits. Use trusted deterministic policy code; this is not a sandbox. The JavaScript interface has strict TypeScript source and installed-package checks. The Python source has a separate awaitable application-owned document adapter; see CLIENTS.md for its exact contract and native qualification.
