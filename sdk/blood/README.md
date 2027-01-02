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

## Consume an existing saved Compose decision

Use the separate local `saved` package (`janus_saved_local`) when your
application needs to inspect and act on a saved JSON Compose review from a
cooperating application-owned storage provider. It does not enroll an owner,
evaluate policies or run a comparison. The existing registered-project and
resident clients remain separate.

Add the local path dependencies to your Blood application package’s `deps`
(the example assumes a sibling Janus checkout), granting only `.Process`.
The original library supplies the shared typed results and action enum:

```blood
Dep { name: "janus_saved_local", source: .Path { path: "../janus/sdk/blood/saved" }, caps: [.Process] },
Dep { name: "janus_local", source: .Path { path: "../janus/sdk/blood/lib" }, caps: [.Process] }
```

The application needs an absolute trusted Janus launcher, an absolute
configuration path, and the independently retained original owner. For example,
a cooperating application executable may use this existing bridge configuration:

```json
{"schema":"janus.compose-decision/1","transport":"executable","executable":"/absolute/app-storage","args":["--resource","library-east"],"timeoutMs":1500}
```

For an application-owned HTTP endpoint, use the existing `http` configuration
with an explicit endpoint and optional headers, timeout and CA file. See
[the shared saved-decision configuration](../../NATIVE-TYPED.md#native-portal-saved-compose-decisions).
Keep configuration private when it contains credentials; the application
continues to own authorization, projection and atomic state/journal storage.

```blood
let c = janus_saved_local.open(launcher, config, original_owner)?;
let card = c.inspect(review_id)?;
let review = card.review;
// Read review.quotes_json, card.pin and the current status before choosing.
// Only after explicit approval of an eligible saved index and persistence
// of the original identity and request key:
// let adopted = c.approve(review_id, selected_index, approval_key)?;
```

The API returns `SavedReview` with the typed review, owner and evidence pin;
`approve`, `undo` and `recover` return the existing typed receipt.
`state()` and `evidence(review_id)` return application JSON.
Use `undo(review_id, reversal_key, approval_key, adoption_receipt_id)` to
reverse a still-current adoption. Retain the original owner, review ID, chosen
index, request key and adoption receipt ID in durable application storage.

Use one operation at a time. After a dispatched failure, the logical client
becomes inactive. Reopen the same trusted configuration with the original owner
and call `recover(review_id, janus_local.Action.Adopt, approval_key)`, or
`Action.Undo` with the reversal key. Do not retry a mutation to discover whether
it committed. Missing confirmation does not mean the application rolled back.

The adapter starts one existing trusted bridge child per operation. It checks
one LF-terminated response from raw stdout bytes, rejects invalid UTF-8 and
duplicate decoded JSON field names, verifies owner and operation, and checks
receipt identity, revision, selected index and reversal parent as applicable.
The original bridge verifies saved evidence and request keys. These checks are
not independent authentication of an untrusted bridge or arbitrary application
schema. Requests and accepted replies are capped at 1 MiB including LF.
The native command has a five-second budget; the bridge uses its existing
shorter deadline. This is not a hard real-time guarantee or a hostile-child
sandbox. The normal bridge emits only short diagnostics; the Blood standard
library can still capture stderr before the adapter checks its size.

The existing runnable `saved_example` workspace member accepts the same
launcher/config/owner arguments. From the source checkout, with the installed
Blood and Clang toolchain and its existing offline standard library:

```sh
cd sdk/blood
blood build janus_saved_example.main --offline --release --opt 2 -o /tmp/janus-saved
/tmp/janus-saved /absolute/janus/sdk/janus /absolute/config.json ORIGINAL_OWNER inspect REVIEW_ID
```

This inspects a real review already prepared by its cooperating application.
The native qualification builds that source and exercises a Node-owned
normalized SQLite library allocation and a separate loopback HTTP workshop.
The Blood client selects an explicit nonwinner, returns the exact Node
receipt, refuses stale state and a wrong reversal parent, recovers after the
application commits and the reply is lost, and reverses without changing
unrelated tenant rows. It also refuses malformed frames, a corrupted selected
index after commit, oversized output and a nonresponsive child.

Run the complete demonstrations from the checkout root:

```sh
python3 -BS qa/blood-saved-compose.py --blood "$(command -v blood)" --clang "$(command -v clang)"
```

Use the existing installed offline toolchain and a writable temporary compiler
cache. This is a source package, not a native binary distribution.
