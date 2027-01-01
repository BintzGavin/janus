# Compare a repair schedule in application memory

This ordinary application holds a technician's list of pending and scheduled jobs. Four policies choose an urgent, short, same-zone, or long job. Compose evaluates ordered sequences against the same queue, measures weighted work completed and elapsed time including travel, and retains the candidate before an operator adopts it. No jobs are actually dispatched.

From the source checkout:

```sh
node examples/repair-queue/compare.mjs
node examples/repair-queue/compare.mjs --apply-best
```

The first command only compares. The explicit second flag adopts one eligible schedule in the disposable session, then reverses it. The process exits without persistent application state.

Use the same plan against a regular JSON file with `session(path,{create:true})`, a real existing SQLite document row with `sqliteDocumentSession(db,{table,id,create:true})`, or application-supplied storage with `documentSession(storage,{create:true})`. The plan and exact archived policy evidence do not depend on that choice. The application owns the connection, table and transactional write protocol.

```sh
node qa/compose-document-backends.mjs
```

The qualification independently selects each scheduled job and computes its total against 64 ordered routes across four providers. It also checks a newly authored suffix, replay with the original source files removed, explicit approval, keyed recovery, complete reversal, stale-state rejection and unrelated SQLite rows. A process-lifetime memory session has no restart recovery, while the dedicated file and SQLite document retain the original owner and receipts.

The benchmark measures seven fresh reviews per backend after enrollment, using the same plan and an identical evidence pin. Memory avoids writing the decision record to disk; durable stores pay for their own persistence. See [raw samples](results.json). These are local application observations, not equivalent durability or a distributed-transaction guarantee.
