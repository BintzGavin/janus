# Janus Rust source SDK

This dependency-free Rust crate calls a trusted local Janus registered-project SDK. It has no registry dependency and no native service-socket requirement. It is a source/path dependency, not a package registry release.

With a Rust 1.88+ toolchain, use the crate as a path dependency from another project:

```toml
[dependencies]
janus-local = { path = "/path/to/janus/sdk/rust" }
```

The native client pins the descriptor's original owner separately. It exposes state, history, review, inspect, resume, keyed approval, keyed reversal and receipt recovery. The application continues to own its state and rules. Example:

```rust
use janus_local::Client;

fn read_state() -> Result<String, janus_local::Error> {
    let client = Client::new("/path/to/janus/sdk/janus", "/path/to/target.json", "recorded-owner")?;
    client.state()
}
```

The returned result is the JSON value as text. Decode it into your application's own types as appropriate. The review method accepts a one-line trusted JSON alternatives array, an application metric and a typed `Order`. Unknown or malformed application inputs are validated by the cooperating SDK and application. This crate does not runtime-validate arbitrary untrusted application schemas.

Use one explicit approval decision at a time. Save the original owner, review ID, chosen index and request key in durable application storage before approval. A lost or uncertain reply requires separate `recover` using that original identity and key; do not resend a mutation. A reversal uses a new key and the original approval key. See [the common client guide](../../CLIENTS.md).

## Build and run

From the Janus clone root:

```sh
cargo test --offline --locked --manifest-path sdk/rust/Cargo.toml
cargo build --offline --locked --release --example client --manifest-path sdk/rust/Cargo.toml
sdk/rust/target/release/examples/client "$PWD/sdk/janus" "$TARGET" "$OWNER" state
python3 -BS qa/rust-source.py "$(command -v cargo)"
```

The integration test builds this source offline and exercises real, disposable Node-owned JSON and Python-owned SQLite registered applications: review, explicit approval, recovery from Rust and Python, reversal, owner mismatch and refusal of an unkeyed operation. It also intentionally commits a fixture adoption and loses its reply; separate recovery confirms one revision advance and then reverses it. No production data is touched.

This client starts a single SDK child per operation, with a five-second deadline and 1 MiB cap on its input and each output stream. The child's environment is minimal; a trusted launcher should select the installed Python/Node toolchain as necessary. On deadline the client attempts to terminate the launcher; it does not supervise arbitrary detached descendants or provide sandboxing. A missing response is always uncertain. Use the persistent SDK stream for throughput-sensitive work. The verified source route uses Rust 1.88.0, Linux GNU, Python 3.12, Node 24 and no service socket. Other host and transport profiles require separate qualification.
