# Peer • supervised loopback preview

Use Peer when a cooperating Node application needs to let one client prepare alternatives and another authorize a change. The application keeps its store, owner ID and receipts. The SDK and private Unix sockets remain the default. Peer is a separate Node module and has no automatic route from the CLI, Pipe or native clients.

**Use synthetic data on one trusted Linux x86-64 host.** Peer binds only to IPv4 loopback. It provides no remote service, security certification, key management or isolation between processes sharing credentials. All enrolled roles see the same application data, including decision inputs, exposed state, saved request keys and receipts.

## Try it (historical RC14 installed release kit)

Historical private RC14 binary kit: from the extracted JanusLocal folder after installing RC14 to local, run the following with Node 24.22.3, Python 3.12 and the existing OpenSSL CLI. The example used OpenSSL 3.5.7.

```sh
python3 -BS janus-0.2.0-rc.14.pyz peer local
node examples/peer/demo.mjs local/current
```

The installer adds only `local/current/peer/loop.mjs`. It never provisions credentials or starts a listener. Status reports file activation and integrity only. The demo generates one-day test certificates in private temporary storage. It runs all roles under one account in one process and opens an ephemeral port on 127.0.0.1. Five additional donation boxes change the required van. Enter **1** for express, **2** for cargo or press Enter to skip approval. A separate observer connection reads the chosen receipt. The demo closes the listener and discards its temporary data on normal exit. If interrupted, protect any remaining test directory and retire it after the process stops.

## Embed in a test application

Use a dedicated test CA. Supply each identity as an object with `ca`, `cert` and `key` PEM buffers. The server certificate must have the IP subject alternative name 127.0.0.1. Each enrolled client needs a unique leaf certificate. Distribute the CA and each peer's expected public certificate through a trusted channel. Give each participant only its own private key. Keep private material out of the installation, source, logs, command arguments and receipts. Do not use shared test fixtures to protect real data.

```js
import {serve} from './local/current/peer/loop.mjs'
const endpoint = await serve(provider, serverIdentity, [
  {cert: plannerCert, role: 'planner'},
  {cert: deciderCert, role: 'decider'},
  {cert: observerCert, role: 'observer'}
])
```

For this historical installed-kit example, use its cooperating RC14 Node provider. See `examples/peer/demo.mjs` for JSON storage. Record the original provider owner separately at enrollment. Only the assigned port needs to change on restart. Do not run a second route to the same provider unless it enforces its own access policy. Peer restrictions cover this listener alone.

```js
import {connect} from './local/current/peer/loop.mjs'
const planner = await connect(port, savedOwner, plannerIdentity, serverCert)
try {
  const review = await planner.review(choices, 'cents', 'min')
  console.table(review.quotes)
} finally {
  await planner.close()
}
```

| Role | Operations in addition to state, history, inspect and recover |
|---|---|
| observer | None |
| planner | review and resume, which can persist or supersede reviews |
| decider | approveKeyed and undoKeyed after explicit authorization |

There are no unkeyed approval or reversal methods. Receipts bind application events and request keys. They do not identify the caller's certificate. Client certificate separation controls operations, not data visibility.

## Recovery and retirement

Save owner, review ID, selected index, operation and unique request key durably before dispatch. Use the approved index with `await decider.approveKeyed(id, index, key)`. A role denial occurs before dispatch. A provider exception, including a stale approval, can close the connection with an uncertain outcome. A timeout cannot cancel a dispatched write.

On `JANUS_REPLY_UNAVAILABLE`, stop writes and reconnect to the original owner with the expected server certificate. Call `await observer.recover(id, 'adopt', key)`. Hold missing or mismatched receipts for owner reconciliation. Never resend a mutation to check its status. Get a fresh decision after any relevant revision change. A separately authorized reversal uses `await decider.undoKeyed(id, undoKey, key)`. Verify the recovered reversal's parent matches the approval event ID.

Stop admission and close clients. Await `endpoint.close()` before closing the provider, changing software or replacing enrollment. Removing a certificate requires closing the listener and starting a new one with the revised roster. There is no online revocation, periodic revalidation of active connections or renewal service. RC13 has a separate opt-in activation. To roll back, stop Peer and use a separately authorized RC13 Unix route with the original application store. Re-updating restores the module in its prior slot. An application must explicitly call serve again.

## Bounds

TLS 1.3 with mutual certificate verification, pinned leaves and ALPN janus-loop/1. One outstanding operation per connection. Up to 32 enrolled clients and 16 connections. Frames use the keyed subset of janus.ipc/1 with 1 MiB requests and 8 MiB replies including delimiters. Five-second Node exchange, handshake and partial-frame timers. A 30-second idle timeout applies to connections. A continuously active session has no fixed lifetime. The storage provider retains its separate limits. No public endpoint, distributed transaction or power-loss guarantees.
