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

## Opt-in resident raw results (Linux)

A throughput-sensitive native app can maintain one serial Janus stream using
the existing [resident supervisor](../../RESIDENT-STDIO.md). The standalone
`Client` remains one SDK launch per call. Both transports return the same raw
JSON strings; decode and check application data, selected decisions and receipt
identities in your app. No JSON parser or registry dependency is added.

Open the stdin and stdout locks using the actual target and original-owner
arguments provided by the supervisor. For example:

~~~rust
use janus_local::{Error, Resident};

fn read_state(target: &str, original_owner: &str) -> Result<String, Error> {
    let stdin = std::io::stdin();
    let stdout = std::io::stdout();
    let mut client = Resident::open(stdin.lock(), stdout.lock(), target, original_owner)?;
    let state_json = client.state()?;
    let _ = client.close();
    Ok(state_json)
}
~~~

Run the compiled application through the existing supervisor:

~~~sh
python3 -BS sdk/janus_resident_run.py /absolute/launcher /absolute/target.json ORIGINAL_PINNED_OWNER /absolute/client
~~~

Standard input and output are reserved for the protocol. Put human-readable
diagnostics on stderr or in application-owned channels. The Rust client
checks bounded UTF-8 frames and raw response framing. The trusted supervisor
authenticates the pinned owner, validates the complete JSON response envelope,
enforces deadlines and owns process cleanup. Do not use this API with an
arbitrary untrusted stream or treat the target and owner labels as independent
authentication.

After dispatch, an exchange failure (including a remote error) makes the
session inactive. Stop further writes, exit and inspect or recover with the
original retained target, owner, review and key. Never automatically retry a
mutation. Pre-dispatch argument rejection sends no bytes. `close(self)`
consumes the logical session and returns the caller's handles; the app exits
so the supervisor observes EOF.

The native qualification is:

~~~sh
python3 -BS qa/rust-resident.py "$(command -v cargo)"
~~~

It compares ten real warehouse operations against JSON and SQLite owners,
using the same native caller and a test-only file channel to let the Python
controller validate the raw results. It verifies explicit nonwinning
approval, reversal, owner receipt identity, unrelated data, and separate
recovery after a malformed reply following a real commit. It is a source
checkout feature; Rust compiler binaries or native Rust SDK artifacts are not
included in npm/wheel packages.

For an optional validated typed Review/Receipt API on both transports, see the [typed companion path crate](typed/README.md). The default raw crate stays dependency-free.
