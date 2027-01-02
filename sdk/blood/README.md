# Janus Blood source SDK

The native Blood library calls a trusted, local Janus registered-project SDK. It does not require external Blood packages or a native service socket. It works with application-owned JSON and SQLite providers through the same receipt protocol used by the Python, JavaScript, Rust and Portal clients.

This is a source workspace, not a bundled Blood toolchain or a registry release. The source was tested with official Blood 0.0.28 and 0.0.30, Clang 19.1.7 on Linux x86-64, Python 3.12.16 and Node 24.24.0. Blood remains an early pre-alpha compiler; other versions and platforms have not been qualified here.

The reusable package is `lib`. The example is a separate member with only a local path dependency. An application using the package inside a shared Blood workspace grants the library `.Process`; the application retains its own state, schema and approval decisions. Example:

```blood
let client = janus_local.Client {
    launcher: "/absolute/path/to/janus/sdk/janus",
    target: "/absolute/path/to/target.json",
    owner: "recorded-original-owner",
};
let current = client.state()?;
```

The methods `state`, `history`, `resume`, `inspect`, `review`, `approve_keyed`, `undo_keyed` and `recover` return the JSON result as text. `review` accepts a trusted one-line JSON alternatives array, a metric and an `Order`. The caller supplies a unique operation key and explicit approval after reviewing the state difference. Persist the original owner, review ID, chosen index and key before dispatching a mutation. If the response is lost, stop writing and use `recover` with the original key; do not automatically replay the mutation. Undo requires a separate key and the original approval key. See [the common client guide](../../CLIENTS.md).

From the repository root, using an installed Blood and Clang toolchain:

```sh
python3 -BS qa/blood-source.py "$(command -v blood)"
```

That test builds the actual example, checks malformed/ambiguous replies and a five-second child deadline, and exercises both disposable providers. It performs a review, keyed adoption, cross-client Python receipt recovery, reversal, wrong-owner and missing-key controls, and a genuine committed adoption whose reply is deliberately suppressed. It recovers exactly one revision advance before reversing.

The method starts one SDK child per operation, with a minimal environment and a five-second run budget. Requests and accepted replies are limited to 1 MiB, but the Blood standard library may capture up to its 128 MiB default per stream before the adapter rejects oversized output. Its captured text decoder is lossy; use only a trusted launcher emitting valid UTF-8 and the registered SDK framing. This is not a sandbox or a transport for hostile programs. A trusted launcher can explicitly select the installed Node/Python runtime if needed. Use the persistent Janus client for throughput-sensitive operations.

For typed review/receipt results and a real two-backend native warehouse example, see [typed native decision helpers](../../NATIVE-TYPED.md). The raw client methods remain supported.

## Resident typed decisions

For repeated operations in a supervised native application, use the separate
local `resident` package (`janus_resident_local`), without changing existing
`janus_local.Client` calls. The resident package uses Stdio; its local dependency
on the existing one-shot library carries that package's Process grant. The
resident methods themselves require only Stdio, not a new child per operation.
The original Process-only library manifest and its callers are unchanged.

After starting the application through the [Janus resident supervisor](../../RESIDENT-STDIO.md):

    let session = janus_resident_local.open_stream()?;
    defer session.close();
    let review = session.review_typed(choices, "fulfill", janus_local.Order.Max)?;

State, history, inspect, resume, review, approve, undo and recover share the
same typed review/receipt validators as the one-shot client. The session must be
used serially. Close ends its logical lifetime; the supervisor owns the pipes
and process lifetime. Unconfirmed transport or response validation failures
leave the resident session inactive, and it must not send any further request.
Exit and recover against the original owner and original application key using
a separately confirmed connection. There is no retry, implicit approval or
owner substitution. Only protocol messages may go to stdout; use stderr for
diagnostics. Blood source is not included in the npm or Python wheel packages.

The `resident_warehouse` workspace member is a disposable fixture, not an
application approval policy. Build with installed Blood 0.0.28 or 0.0.30 and
Clang 19, then run it with the supplied supervisor as described in
[RESIDENT-STDIO.md](../../RESIDENT-STDIO.md).

To run the native resident and one-shot comparison from the repository root:

```sh
python3 -BS qa/native_blood_resident.py --blood "$(command -v blood)" --clang "$(command -v clang)"
```

Use a writable compiler cache outside the test checkout. The native test
exercises registered SQLite and JSON providers, checks one stream launch
instead of ten per fixture, and verifies that a mismatched committed decision
stops further writes while the original receipt remains recoverable. This
reduces process launches for repeated calls; latency depends on the workload.
