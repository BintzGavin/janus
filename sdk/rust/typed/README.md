# Janus typed Rust client

This optional Rust 1.88+ path crate offers typed decisions and receipts on
the existing trusted local one-shot and supervised resident transports.
The dependency-free raw `janus-local` crate remains unchanged.

```toml
[dependencies]
janus-local-typed = { path = "/path/to/janus/sdk/rust/typed" }
```

Use `Typed::one_shot` for a standalone client, or `Typed::resident` with
stdin/stdout locks and the actual target and owner passed by the
[resident supervisor](../../../RESIDENT-STDIO.md). Both expose the same
methods. `review` returns a `Review` with optional winner and selected
indices, an explicit status, and quote value/flag helpers. `approve_keyed`
requires the index you choose and your durable request key. `recover`
returns a `Receipt` whose internal identity, action and shape are checked
against the requested review. Application state, input and quotes use
Serde JSON values: verify your own business invariants before adoption.

```rust
use janus_local_typed::{Error, Order, Typed, Value};

fn evaluate(launcher: &str, target: &str, owner: &str,
            choices: &[Value]) -> Result<(), Error> {
    let mut client = Typed::one_shot(launcher, target, owner)?;
    let review = client.review(choices, "fulfill", Order::Max)?;
    eprintln!("Review {}: {:?}", review.id, review.winner);
    // The caller chooses and persists its own approval key separately.
    Ok(())
}
```

Use the trusted local supervisor for resident deadlines, original-owner
confirmation and process cleanup. The typed payload decoder uses Serde
with recursive duplicate-key refusal; it verifies protocol fields, not
arbitrary application schemas or cryptographic identity independently.
The existing trusted one-shot launcher remains responsible for its
envelope and local owner connection.

After a dispatched error or typed identity mismatch, the logical session
becomes inactive. Do not reuse it or retry a mutation. Save the original
owner, review ID, chosen index and approval/reversal key before mutation.
On failure, close and exit a resident app, then create a separately pinned
connection to the original target and recover the original key. Invalid
pre-dispatch arguments send no bytes.

## Application-owned storage

Implement `janus_local_typed::storage::Storage` for a local resource and
use `serve_executable_storage` to serve one bounded read or compare-and-swap
request. The application chooses its own resource and transaction. Keep
the reviewed state, its compare identity, and the Janus receipt journal
in the same atomic publication. See the runnable
[dispatch example](examples/storage_dispatch.rs).

Portable decimal numbers use correctly rounded binary64 values. Serde
JSON integer and floating variants have representation-sensitive equality
(e.g. `1` and `1.0`); do not assume raw `Value` equality is a
cross-runtime semantic comparison. Use an application-owned opaque
revision/stamp or a consistently normalized JSON comparison, within the
same storage transaction. A false commit means no write occurred; an
error after dispatch must be reconciled, never blindly retried.

The checked-in lockfile pins the companion's optional Serde dependencies.
With the official locked dependencies already in your authorized local
Cargo cache, run:

```sh
python3 -BS qa/rust-typed.py --cargo /absolute/cargo --cargo-home /absolute/cargo-cache
```

This native qualification runs actual local JSON and SQLite warehouse
workflows through both transports, verifies independently recovered
receipts and unrelated data, and checks wrong selected indices, wrong
receipt identities and duplicate fields after real fixture commits. The
warehouse example is disposable test code, not a production approval policy.

This is a source/path crate, not a registry release; consumers maintain
their own lockfiles and lawful package access. It does not bundle any
compiler or native npm/wheel payload. See the [dependency notices](NOTICE.md).
