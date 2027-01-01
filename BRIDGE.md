# Native C client and Python service source

Janus supports an application-owned service and a native client that speaks its local Unix-socket protocol. The application owns its database and rules. The C client uses an opaque session and the C11 header; its implementation uses C++17 and C, with standard GNU/Linux runtime libraries. The client source is included; no precompiled library, wheel, or package-registry account is required to compile it.

## Build from source

From the clone root, use a supported trusted Linux GNU environment with GCC and G++:

```sh
REPO="$PWD"
WORK=$(mktemp -d)
sh "$REPO/native/build.sh" "$WORK/client"
cc -std=c11 -I"$WORK/client" "$REPO/examples/bridge/history.c" \
  -L"$WORK/client" -l:libjanus_local.so.1 -Wl,-rpath,"$WORK/client" -o "$WORK/history"
```

The build uses a new output directory and produces `janus.h` and `libjanus_local.so.1`, exposing the ten existing public C functions and the additive resident opener. It performs no installation or download. The library depends on the host C/C++ runtime; this is not a cross-platform binary guarantee. To read history for an existing cooperating service, pass its trusted descriptor path and independently saved owner ID:

```sh
"$WORK/history" "$TARGET" "$OWNER"
```

The descriptor schema is `janus.target/1`, with `owner` and an absolute `socket` path. Use a private socket directory where only authorized application users can reach it. Owner identity is separate from operating-system access control. Use one session on an owning thread. Copy borrowed response text before the next call or close. The client has a five-second exchange deadline and bounded encoded request (1 MiB) and reply (8 MiB) sizes. See [CLIENTS.md](CLIENTS.md) for the protocol and [native/janus.h](native/janus.h) for signatures.

## Run a disposable integration check

With Python 3.12, a compiler and permission to create local Unix sockets, run:

```sh
python3 -IBS "$REPO/qa/native-source-smoke.py"
```

The check builds the C library and sample operators, starts a disposable Python SQLite service, compares packing choices, adopts one, reconnects and recovers the receipt, reverses it, then compares the C and Python receipts and ordinary database state. It never touches a real database or sends external requests. The source build and C linking were verified on the Linux cloud host; the local socket portion is unqualified on that host because Unix-socket creation is blocked by its sandbox. The earlier private RC14 client was qualified separately; a successful compilation is not a fresh runtime qualification.

## Recover a write

Before dispatch, durably save target, original owner ID, review ID, selected index and unique request key in your application's own storage. If a response is unconfirmed, stop writing. Reconnect to the original owner and use `janus_recover(s, review_id, "adopt", request_key)`. A missing receipt is uncertain, not proof that the operation failed. Do not automatically replay a write. A reversal requires a separate explicit decision and a fresh request key, and the recovered reversal must refer to the prior adoption event.

The separately packaged Python wheel is optional and not bundled in this checkout. Python applications can use the standard source SDK directly as shown in [CLIENTS.md](CLIENTS.md). Nothing is registered to a public package registry by this build.

## Use an existing native C application without a service socket

The source client can also operate through the trusted Linux resident supervisor for registered local JSON and SQLite owners. Build the library and link [the repair-slot C example](examples/native-resident/repair.c), then invoke the existing supervisor with absolute source launcher, target, pinned original owner and executable paths.

```sh
cc -std=c11 -I"$WORK/client" "$REPO/examples/native-resident/repair.c" \
  -L"$WORK/client" -l:libjanus_local.so.1 -Wl,-rpath,"$WORK/client" -o "$WORK/repair"
python3 -BS "$REPO/sdk/janus_resident_run.py" "$REPO/sdk/janus" "$TARGET" "$OWNER" "$WORK/repair"
```

Call `janus_open_resident` once inside the supervised app, using the actual target and pinned owner passed by the supervisor. Standard input and output are reserved for protocol frames; use stderr for diagnostics. The supervisor binds the original owner before starting the app. The C function consumes its greeting; it does not independently authenticate an arbitrary stdin stream. Calls are serialized on the owning thread. This route uses the same public functions and borrowed response lifetime as the socket client, with bounded 1 MiB requests and replies (reply limit excludes the greeting). It closes the logical session after an unconfirmed exchange, a remote refusal or no matching receipt; use a new original-owner supervisor for recovery. An approval replay after reversal is not a confirmed approval; inspect and recover the original keyed adoption instead. The socket path remains unchanged.

Run `python3 -BS qa/native-c-resident.py` for actual registered JSON/SQLite owners, independently recovered receipt and reversal, wrong-owner refusal, and two injected malformed responses after actual commits. Run `python3 -BS qa/native-c-resident-correlation.py` for real reversed-approval and nested receipt mismatch controls, a missing receipt, and the silent pipe deadline. No network or socket is needed. The test explicitly pins the installed Node path when it is outside the supervisor's minimal PATH. The test is local source qualification, not a new packaged binary or generic external-provider guarantee.

## C++17 resident client

The same source build also copies [janus.hpp](native/janus.hpp), a standard-library-only C++17 wrapper over the existing C bridge. It makes the resident session move-only and closes its logical handle in the destructor. Replies own their JSON/diagnostic text and correlated review, receipt and parent IDs; a later call or close does not invalidate them. `Code`, `Order`, `Action` and `UndoKeys` make the operation boundaries explicit. Application-defined choices and states remain JSON, using the same checked C bridge and protocol, not a second JSON implementation.

Build the [C++ repair example](examples/native-resident/repair.cpp) against the local client output:

```sh
g++ -std=c++17 -I"$WORK/client" "$REPO/examples/native-resident/repair.cpp" \
  -L"$WORK/client" -l:libjanus_local.so.1 -Wl,-rpath,"$WORK/client" -o "$WORK/repair-cpp"
python3 -BS "$REPO/sdk/janus_resident_run.py" "$REPO/sdk/janus" "$TARGET" "$OWNER" "$WORK/repair-cpp" plan
# A separate explicit decision, after checking the original-owner adoption:
python3 -BS "$REPO/sdk/janus_resident_run.py" "$REPO/sdk/janus" "$TARGET" "$OWNER" "$WORK/repair-cpp" reverse
```

The example is for the disposable repair fixture, not an application-independent choice policy. It saves the original owner, review, chosen index and request keys before the first dispatch and refuses an existing intent file. The reverse phase uses the saved original owner and recovers the adoption before issuing a separate explicit reversal. Use application-owned durable storage and unique request keys in a real program.

Inside an existing supervised application:

```cpp
using namespace janus::local;
auto session = Session::open_resident(target, original_owner);
if (session.open_code() != Code::ok) return 1;
const Reply review = session.review(choices_json, metric, Order::max);
if (!review.ok()) return 1;
// Persist the user's selected index and unique request key before approving.
// review.winner is evidence, not permission to use it automatically.
```

Call `approve`, `inspect`, `recover`, `undo`, `state`, `history` or `resume` with explicit arguments. A reply is confirmed only if `ok()` is true. No method retries or reopens a session. On a remote refusal, unconfirmed reply or missing receipt the logical handle closes; reconnect through a new supervisor pinned to the same original owner. A missing receipt is not proof that a write failed. The wrapper rejects embedded NUL in C-string inputs before dispatch. An invalid argument does not itself close a live session. Exceptions while copying a dispatched response also close the handle; stop writes and recover using the original key. `open_code()` reports the original open operation, and `has_handle()` reports only a local logical handle, not provider reachability.

Use one resident session per supervised process, serialize all calls, and move or destroy it on the owning thread. Standard input/output remains reserved for protocol traffic; the existing supervisor owns and reaps child processes. The C++ wrapper does not authenticate arbitrary pipes, spawn its own server, or add network access. It is source-only Linux GNU qualification; the C socket path is unchanged and no C++ socket or cross-platform package is claimed. The npm and Python source package boundaries and C ABI exports are unchanged.

Run `python3 -BS qa/native-cpp-resident.py` to build both the existing C and new C++ operator and run independently checked registered JSON and SQLite repair lifecycles, including move ownership, preserved response text, invalid NUL input, wrong owner, no receipt, a corrupt post-commit response and separate keyed recovery/undo. This exercises the actual C bridge and supervisor rather than a simulated transport.
