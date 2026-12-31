# Janus Keys for LevelDB

Compare proposed actions against an application's existing LevelDB keys. A single synchronized batch saves the chosen changes, previous values, revision and approval. A reversal restores the affected keys and advances the revision again.

## Requirements

Use one cooperating Node application on the Linux x86-64 host in README. It owns one ClassicLevel handle with UTF-8 keys and JSON values. Stop other writers before enrollment. All later writers must use the same provider queue. Keep the database outside the software prefix.

Supply an **existing trusted absolute package directory** for classic-level 3.0.0 with Node 24.22.3. The tested glibc prebuild is `prebuilds/linux-x64/classic-level.node`, 480,800 bytes, SHA-256 `48843c7375f755db2b80d37bc26b075b74df584820b26dd1dc9cd7b323575143`. See `provenance.json` under `keys.external` for the observed JavaScript dependencies. Selection checks the package name, version, native file digest, Node build and loaded native path. The operator must verify the JavaScript package and its dependencies separately. Selection executes code from that trusted directory.

## Run the shipping example

From the extracted JanusLocal directory after installing to local, set CLASSIC_LEVEL to the existing absolute directory containing the driver's package.json.

```sh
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

## Upgrade and rollback

RC14 can reopen the original Keys 1 store with its saved owner and rules. Stop all processes before switching software. Preserve the closed LevelDB directory, contract, rule source, owner record and request journal as one recovery set. The SDK project backup tool does not cover this database. The RC13 slot needs Keys enabled and the same pinned driver for service after rollback. Verify the owner before resuming. A software switch never compensates a decision. No power-loss, network, distributed or external delivery guarantee is provided.
