# Opt-in resident native application transport

Linux only. The existing process-per-operation Portal, Blood and Rust defaults remain unchanged. This raw source helper and Python supervisor reuse the existing `janus stream TARGET ORIGINAL_PINNED_OWNER` keyed JSONL protocol. Not a new server, socket, database or approval mechanism. Use only trusted local applications and trusted absolute launcher/program/target paths. The supplied warehouse native example is disposable fixture code, not a real application approval policy.

Compile `examples/native-resident/main.portal` with a supported separately installed Portal compiler, e.g. `portal compiler --edition graph-v1 build examples/native-resident/main.portal --source-root "$PWD" -o /absolute/client`. Run `python3 -BS sdk/janus_resident_run.py /absolute/launcher /absolute/target.json ORIGINAL_PINNED_OWNER /absolute/client`. The supervisor first attaches the pinned original owner; only then does it start the application, passing target and owner as the first two arguments. Subsequent arguments are application-owned.

Standard input/output are reserved for the serial protocol: read the exact ready line, write one bounded JSON request with newline, flush and read its reply before the next request. Diagnostics go to stderr or an application-owned file. `sdk/janus_resident.portal` supplies `open_stream`, `exchange`, `close_stream`. Returns raw JSON application data; the existing one-shot typed clients retain their original transport. No automatic selection, fallback, retry or new owner.

Each request is validated using existing `janus_stream.request` grammar, including the keyed-only mutation allowlist. Frames limited to 1 MiB for requests and 1 MiB minus ready-line bytes for replies; response envelope must have exactly one result or string error member, encoded as valid UTF-8 JSON with duplicate keys/nonfinite numbers rejected. A five-second budget applies to startup, each forwarded exchange, partial app frame and bounded shutdown; idle time between requests belongs to the app. Known direct child groups are killed/reaped on failure, including normal SIGTERM cancellation; SIGKILL and detached or leaderless descendants are outside the guarantee. Stderr is inherited, not captured in memory. This is not a sandbox or hostile launcher authentication mechanism.

The app must durably retain original owner, review ID, selected index and unique approval/reversal keys before mutations. On timeout, malformed response, process loss or cancellation, stop writing and inspect/recover on the original owner with the original key; a failed transport does not prove no mutation committed. The supervisor never replays a request. Normal app-originated rejections remain distinct from transport failure, but do not independently establish mutation absence.

## Local source package installations

The npm tarball and pure-source wheel include runner, raw resident .portal helper and this guide. Neither includes a compiler, compiled native app or native typed SDK libraries. Use the helper from the matching installed package to compile your own application.

After the existing offline npm pack/install workflow, from an application directory:

    J=$(realpath node_modules/@swirlcreative/janus)
    python3 -BS "$J/sdk/janus_resident_run.py" "$J/sdk/janus" /absolute/target.json ORIGINAL_PINNED_OWNER /absolute/client

After the existing local offline wheel installation in a dedicated Python virtual environment:

    "$VIRTUAL_ENV/bin/janus-source-resident" "$VIRTUAL_ENV/bin/janus-source-stream" /absolute/target.json ORIGINAL_PINNED_OWNER /absolute/client

Wheel janus-source-stream accepts only the existing stream TARGET ORIGINAL_PINNED_OWNER command, and is bound to the environment's Python. The source helper sits within swirlcreative_janus_source; the guide is in share/doc/swirlcreative-janus-source/. Do not disable site packages when invoking installed modules. The launcher runs with the existing native client's minimal PATH /usr/bin:/bin; where required runtime binaries reside elsewhere, provide a trusted absolute launcher that explicitly selects those runtimes. Node-owned and socket workflows not newly qualified by this prototype.

## Qualification

`python3 -BS qa/native_resident.py --portal /absolute/portal --faults --benchmark` exercises a real registered SQLite fixture, explicit non-winning adoption, independent exact receipt/reversal recovery, unrelated-row preservation, wrong owner and malformed/oversized/unkeyed request/reply faults, bounded stalled reply, cancellation during idle and committed-but-unacknowledged mutation, and alternate native process-per-operation vs supervised resident timings. Installed smoke uses `--mode npm --package-root /absolute/node_modules/@swirlcreative/janus` or `--mode wheel --package-root /absolute/venv` with --portal and actual installed helper/launcher. Results qualify only the actual tested Linux toolchain/provider, not typed parity or generic socket/Windows support; separate Blood and Rust source routes are below.

On the qualified Linux x86-64 host with Portal RC22, three alternating pairs of this native SQLite warehouse lifecycle completed the same ten operations and verified the same outcome. The measured median elapsed time was 1,511.9 ms for ten process-per-operation launches versus 207.0 ms for one resident stream (about 7.3× on this sample). This includes process startup and is not a general latency, throughput or token-efficiency guarantee.

### Typed Portal sessions

Portal callers can import `sdk/janus_resident_typed.portal` (in the
same directory as `janus.portal` and `janus_resident.portal`). The
typed functions borrow one explicit owned `stdin_reader`; open it
once, pass it to state, review, inspect, resume, approve, recover and
undo, then close it on either success or failure. The requests and
typed `janus::Review` / `janus::Receipt` checks are shared with the
one-shot client. The quote helpers retain the same value and flag API.
The raw resident and standalone one-shot APIs remain available.

On an uncertain result, stop further writes, close or exit, and recover
using the original owner, review identity and application-owned retry
key. Do not resend blindly or reuse a closed reader. This does not
provide recovery for callers that ignore errors or choose a different
owner.

The npm and pure-Python source packages include the three Portal source
modules; the Portal compiler remains a separate installation. Blood also has a separate
opt-in resident source package below. The example
`examples/native-resident/typed.portal` uses a disposable warehouse,
with an explicit non-winning approval and a verified reversal.

Run the native qualification:
```sh
python3 -BS qa/native_typed_resident.py --portal /absolute/portal --benchmark --negative
```

### Typed Blood sessions

The source checkout contains the separate local package
`sdk/blood/resident` (`janus_resident_local`). It uses the same supervisor
and protocol as the Portal helper, with the existing native Blood
`Review` / `Receipt` response validators. Its methods use the pinned
Blood 0.0.28 standard library's bounded `Stdio.read_in_max` and
immediate `Stdio.write_out_no_sigpipe` primitives. There is no additional
process spawned by each resident operation. The separate package declares
Stdio and the existing local one-shot dependency's Process grant; all
resident method signatures require only Stdio. The legacy one-shot
library manifest and API remain unchanged.

Open once and defer close; call the typed methods serially. Close marks
the logical session inactive; physical descriptors and subprocesses are
owned by the supplied supervisor. On an unconfirmed exchange or typed
response mismatch, the session remains inactive. Stop writing and exit,
then inspect or recover the original retained owner, review identity and
application request key through a separately confirmed connection.
No implicit retries or alternative owners.

From the source checkout, compile the disposable warehouse:

    cd sdk/blood
    blood build janus_resident_warehouse.main --offline --release -o /absolute/client

Then invoke the Python supervisor from the repository root as shown above,
using an absolute launcher, registered target and original owner. This is
local Blood source support; native Blood libraries and compiler binaries
are not npm/wheel payloads.

Native qualification (existing local Blood and Clang executables):

    python3 -BS qa/native_blood_resident.py --blood /absolute/blood --clang /absolute/clang

It compares the ten-operation fixture through one supervised resident
stream and ten one-shot streams. The fixture chooses an explicit
non-winning eligible plan, verifies both keyed receipt identities and
reversal, and deliberately substitutes a wrong selected index after a
real committed adoption to ensure the application stops without retry.

### Raw Rust sessions

The dependency-free local source crate in [sdk/rust](sdk/rust/README.md)
also exports a serial supervised resident client. It returns raw JSON strings
using the existing supervisor's validated envelope, and preserves the
process-per-operation default. The Rust application is responsible for
decoding and verifying semantic response fields; this is not typed
Review/Receipt parity with Portal or Blood.

Run the native JSON/SQLite source qualification with an existing Rust
1.88+ toolchain:

    python3 -BS qa/rust-resident.py /absolute/cargo

The Rust path crate and its examples remain source-checkout-only, not a
registry release or npm/wheel native payload.

## Native C source client

The optional Linux C11 ABI provides `janus_open_resident` in addition to its existing Unix-socket opener. Link the C/C++ source library and run the executable through this same supervisor. See [the C build and lifecycle guide](BRIDGE.md#use-an-existing-native-c-application-without-a-service-socket). No additional protocol, service, compiler or package dependency is required beyond the C/C++ host toolchain already used by the native client.

## Java 21 source client

The dependency-free [Java resident client](sdk/java/RESIDENT.md) reuses this
same existing supervisor. Review/Receipt results are typed, the application
explicitly selects a decision from immutable inspected evidence (rechecked
before approval dispatch), and approval and reversal receipts are
correlated with inspected and recovered original-owner evidence. The client
has no independent deadline or process manager; the trusted supervisor owns
those boundaries. After a dispatched refusal or unconfirmed result it retires
the logical session. Reconnect with the original owner and recover the
original key, without resending a mutation. The Java source-checkout fixture
and actual JSON/SQLite qualification are in [the example](examples/java-resident/README.md).
