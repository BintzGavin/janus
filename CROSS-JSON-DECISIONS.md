# Consume a saved Compose JSON decision from Python

A Node application can prepare a Compose JSON review against an application-owned resource. A trusted Python application can later inspect, explicitly adopt, reverse, or recover that exact saved choice on the **same** owner and journal, without running JavaScript or moving the business data into a different database.

```js
// Node owner; application supplies its own atomic storage adapter.
const s = await asyncDocumentSession(storage, { create: true });
const owner = s.owner;
const review = await s.compare('/absolute/path/plan.json');
// Persist owner independently; convey review.id and evidence pin through your
// existing trusted business workflow. Inspect the alternatives before deciding.
```

```python
from swirlcreative_janus_source.compose_document_client import ComposeDocumentClient

# The application supplies the existing storage adapter and original owner.
# This client does not enroll a new owner.
with ComposeDocumentClient(storage, owner=original_owner) as session:
    evidence = session.evidence(review_id)
    # Inspect/verify review_id, evidence pin, eligibility and business intent.
    # Only with explicit authorization to select a particular eligible index:
    receipt = session.approve(review_id, chosen_index, approval_key)
    recovered = session.recover(review_id, 'adopt', approval_key)
    assert receipt == recovered
```

Use a new reversal key and the original approval key for `session.undo(review_id, reversal_key, approval_key)`. The receipt is returned from the same confirmed commit, not reconstructed by issuing a second storage read. The Python client preserves the existing Node evidence pin, review identity, and native receipt format; Node can subsequently recover these receipts and replay its original policy evidence.

## Same application resource, not a language or database migration

The Python application provides trusted synchronous `read()` and `commit(prior,next)` functions following the existing document contract. They must project the exact same JSON-compatible business state and native metadata as the Node adapter, obtain a consistent isolated read, compare the entire previous pair (including owner identity, state, revision, and journal), and atomically publish next state and next metadata in the *same* resource transaction. Store business data in ordinary tables if the application's projection and transaction validate their exact result. Other participating writers must preserve the journal and advance revision; even a changed state at an unchanged revision invalidates the old snapshot.

The owner is pinned; no implicit enrollment, ownership transfer or translation between JSON-document and Python relational Compose profiles is performed. Use one outstanding operation per client; the shared resource adapter handles independently opened owners' CAS conflicts. The Python application retains its database connection.

The client verifies the existing native decision, full canonical Compose evidence pin, quoted effects, writable field, metrics, saved base, and first-eligible-index tie semantics. It checks historical receipts against the pinned selected projection, exact input/quote, expected revision, request keys, and reversal parent. These are self-consistency checks, not authenticity or a policy replay. It applies the selected archived projection without executing score or policy source. The Python consumer does not evaluate, extend, replay or authorize arbitrary JavaScript policy files. The Node evaluator remains responsible for preparing/replaying JavaScript-source evidence. A separate native Python data-draft operation is available for application-owned scoring callbacks; it produces recorded, non-replayable evidence rather than JavaScript source. The native Python relational SQLite Compose profile remains separate and unchanged.

The journal, archived evidence, and both application adapters must be trusted. Content hashes detect changes relative to saved evidence, but do not authenticate a maliciously rewritten database or prove that a policy is safe or semantically correct. Supported values match the existing Compose JSON subset; this is not a general serializer or schema migration.

## Recorded native Python drafts consumed by Node

A Python owner can use `compare_drafts` to record native application-scored alternatives without a JavaScript evaluator. The result is a separate evidence kind, `compose.native-python-drafts/1`. On the same owner and journal, the Node consumer validates recorded metrics and eligibility and can inspect, preview, explicitly adopt, recover or reverse; it cannot replay, extend or port the original Python callback. A new application-scored comparison must be made in Python. Ordinary JavaScript source-based reviews remain separate and do not reuse the native archive as executable policy.

See [native Python scoring](COMPOSE.md#compare-data-drafts-with-native-python-application-scoring) and the reciprocal file-backed test `qa/python-native-drafts.py`.

## Lost replies

Return `True` from the adapter only after a confirmed atomic commit, or `False` only when it definitely did not publish. Raise if the outcome is not known. The client quarantines further writes on a handle whose commit raised or returned a non-boolean; read-only inspection and recovery remain possible if storage is reachable. Reopen the original owner and recover the original request before another decision. A confirmed receipt does not cease to be confirmed just because a later read is unavailable. No mutation is automatically retried.

## Native qualification

Run `python3 -BS qa/compose-cross-python.py`. The fixture uses a real worker-owned Node SQLite transaction and a real Python sqlite3 connection over the same normalized repair jobs and tenant-specific decision journal. It checks independent schedule outcomes, exact Unicode evidence pin, both directions of approval/reversal/recovery, actual process exit after commit, same-revision stale rejection, a separate connection racing with CAS, uncertain commit quarantine, unrelated tenant rows, and deliberate one-field winner/receipt corruptions. `qa/python-cross-compose-package.py` runs the same exercise with an offline installed namespaced Python wheel.

This is a local normalized SQLite qualification and an application-adapter protocol, not a bundled PostgreSQL driver, generic relational merger, distributed transaction or external-effect reversal. Driver consistency, durability, application schema mapping, and the business meaning of the projection remain the application's responsibility.

## Awaitable Python decision consumers

An asynchronous Python application can use the same saved Node Compose decision and original owner with an application-owned awaitable storage adapter. The client checks the existing evidence, eligibility, ranking and receipts, then applies only the explicitly authorized archived projection. It does not execute JavaScript or evaluate policies.

```python
from swirlcreative_janus_source.compose_async_document_client import async_compose_document_client

async with await async_compose_document_client(storage, owner=original_owner) as session:
    evidence = await session.evidence(review_id)
    # Check the expected evidence and obtain explicit authorization.
    receipt = await session.approve(review_id, chosen_index, approval_key)
    assert receipt == await session.recover(review_id, 'adopt', approval_key)
```

Supply `async read()` and `async commit(prior, next)` under the exact isolated snapshot and atomic state+journal CAS contract. A literal `True` confirms publication; `False` means definite nonpublication. A raised or nonboolean commit response is uncertain. Inspection and explicit adoption or reversal use the same staged snapshot, followed by the actual storage CAS. The client returns the exact receipt, not a second read. It permits one outstanding operation and borrows application storage without closing the driver. Both `approve` and `undo` require explicit request keys; `undo` also requires the original approval key. The client does not enroll owners or expose general state mutation or new comparisons.

If a commit is cancelled while awaiting acknowledgement, its outcome may be unknown even if the driver eventually completes. The original cancellation is preserved with `error.owner` and the handle refuses further writes. Other uncertain commit errors are `CommitUncertain` with that owner. Read-only recovery remains possible if storage is reachable. Recover the original request key using the original owner, and reopen before another decision. Do not replay a mutation to discover its outcome.

Awaitable storage does not automatically make a blocking database driver nonblocking. The application owns its execution strategy. The native fixture `python3 -BS qa/compose-cross-async-python.py` tests a SQLite connection owned by a worker thread, a Node-prepared repair schedule, an explicitly selected alternative, exact receipts, stale-state rejection and post-COMMIT cancellation. It does not imply a distributed database transaction guarantee.
