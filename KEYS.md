# Janus Keys for LevelDB

Compare proposed actions against an application's existing LevelDB keys. A single synchronized batch saves the chosen changes, previous values, revision and approval. A reversal restores the affected keys and advances the revision again.

## Requirements

Use one cooperating Node application on the Linux x86-64 host in README. It owns one ClassicLevel handle with UTF-8 keys and JSON values. Stop other writers before enrollment. All later writers must use the same provider queue. Keep the database outside the software prefix.

Supply an **existing trusted absolute package directory** for classic-level 3.0.0 with Node 24.22.3. The tested glibc prebuild is `prebuilds/linux-x64/classic-level.node`, 480,800 bytes, SHA-256 `48843c7375f755db2b80d37bc26b075b74df584820b26dd1dc9cd7b323575143`. This source checkout does not bundle the driver or its JavaScript dependencies. Selection checks the package name, version, native file digest, Node build and loaded native path. The operator must verify the JavaScript package and its dependencies separately. Selection executes code from that trusted directory.

## Compare policies on a sparse LevelDB snapshot (source checkout)

The optional Compose Keys interface compares alternative deterministic key-edit policies against a single real LevelDB snapshot. It reads only keys actually requested by the policies, rather than copying every record in the database. The comparison reports the precise diff and retains evidence for replay, approval and reversal. The existing JSON and SQLite Compose flows do not require this driver.

From a new scratch directory, using the absolute source checkout path and the pinned driver described above:

```sh
export CLASSIC_LEVEL=/absolute/path/to/classic-level
J=/absolute/path/to/janus/sdk/janus
"$J" compose keys demo draft
```

The demo seeds a synthetic invoice ledger and copies its policies into `draft/policies`. It makes no external payments. Use the returned review ID and index to inspect changes:

```sh
"$J" compose keys diff draft/project.json REVIEW_ID INDEX
"$J" compose keys replay draft/project.json REVIEW_ID
"$J" compose keys approve draft/project.json REVIEW_ID INDEX REQUEST_KEY
"$J" compose keys recover draft/project.json REVIEW_ID adopt REQUEST_KEY
"$J" compose keys undo draft/project.json REVIEW_ID NEW_REQUEST_KEY REQUEST_KEY
```

For your own closed, disposable application ledger, `janus compose keys init project.json LEDGER_DIRECTORY PLAN_JSON` enrolls one owner; `compare project.json` creates a review. `compare project.json PREVIOUS_ID` can reuse unchanged policies only when their dependencies and revision still match. Use the example plan for top-level read/write prefixes, policies and integer scores. The interface also supports `history`, `export` and `recover`.

For an existing open application-owned handle, import `driver` and `open` from `keys/compose/compose.mjs`. Supply the driver, manifest and original owner; reserve the metadata prefix at enrollment. All writes must use the same provider queue. The policy modules execute with the application's process permissions; only trusted deterministic modules are supported. An unchanged revision is required for reversal. This is an optional local experimental source path, not a sandbox, a distributed transaction, an arbitrary process checkpoint, or a power-loss guarantee. No implicit driver download occurs.

The native behavioral regression check from the source checkout is `node keys/compose-checks.mjs` with the pinned driver. It checks snapshot isolation, stale approval/reversal, policy reuse against a fresh result and recovery after a process exits following a synchronized batch before replying.

## Run the shipping example (historical RC14 installed release kit)

From the extracted JanusLocal directory after installing to local, set CLASSIC_LEVEL to the existing absolute directory containing the driver's package.json.

```sh
# Historical private RC14 binary kit only.
rc=janus-0.2.0-rc.14.pyz
python3 -BS "$rc" keys local "$CLASSIC_LEVEL"
node examples/keys/shipping.mjs local/current "$CLASSIC_LEVEL"
```

A counter sale leaves three units in the cheaper warehouse. The refreshed table shows that only the southern warehouse can fill the order. Enter **1** to approve the 406-cent shipment. Type **undo** to restore the order. The counter sale stays recorded. Press Enter at selection to stop without approval. The example creates and removes a temporary database.

The optional installer command activates five files under `local/current/keys`. It neither copies the driver nor saves a driver path. The application supplies its own verified path again on startup. Installer status reports package integrity and activation only. No driver, registry lookup or data access is required by a default installation.

## Use the application database

```js
import {keys} from './local/current/keys/index.mjs'
const {bindLevel, listen} = keys(process.env.CLASSIC_LEVEL)
const owner = await bindLevel(db, rules, {contract: 'dispatch/1', create: true})
const service = await listen(socket, owner)
```

Use an already open db from the selected ClassicLevel package. Reserve `@janus/1/` and an existing nonnegative integer clock key named `revision`, or set `clock` explicitly. Enable once. Save owner.owner separately. On restart use `{contract: 'dispatch/1', expectedOwner: savedOwner}`. Supply a new socket path inside a private directory. Align the contract identifier with the application rules.

See `examples/keys/apps.mjs` for the shipping and media rules. They use two pure synchronous functions.

- `view(get)` reads keys and returns a business summary without the clock.
- `plan(get, choice)` returns `{quote, changes}`. Include boolean ok and an integer metric in the quote. Changes are unique `{type:'put', key, value}` or `{type:'del', key}` entries. The provider binds the quote to these changes with a digest and rechecks it at approval.

Route ordinary writes through `await owner.update(get => changes)`. A raw database write bypasses revision protection. Missing keys read as undefined. Keep values non-null, avoid driver-specific options and use at most 1,024 changes per operation. The owner admits up to 64 operations with one outstanding call per socket. Callbacks and reads run synchronously on the event loop. Existing canonical JSON, receipt and frame limits apply. Large prior values can prevent approval. History and inverse records accumulate.

Use the standard client with a pinned socket target. Call review, then resume after any app edit. Save the decision ID, chosen index and unique approval key before an explicit approveKeyed. If the reply is lost, stop writes, reopen the same owner and use recover to look up the original receipt. Never resend to discover the outcome. Undo requires separate authorization, a fresh key, the original approval key and an unchanged revision. Close clients, then await service.close(), owner.close() and db.close().

## Historical RC13/RC14 kit upgrade and rollback

RC14 can reopen the original Keys 1 store with its saved owner and rules. Stop all processes before switching software. Preserve the closed LevelDB directory, contract, rule source, owner record and request journal as one recovery set. The SDK project backup tool does not cover this database. The RC13 slot needs Keys enabled and the same pinned driver for service after rollback. Verify the owner before resuming. A software switch never compensates a decision. No power-loss, network, distributed or external delivery guarantee is provided.
