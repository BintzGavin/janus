# Janus

**Git branches code. Janus lets agents explore the consequences.**

Writing another implementation has become cheap. Finding out which implementation should exist is still expensive.

Imagine you're improving a job scheduler. Give one agent the task of minimizing wait time, another the task of prioritizing aging jobs, and another the task of improving retries. Let them run their policies against the same queue and clock. Compare the outcomes, take the promising approach into the next round and reuse the experimental setup.

Think Terraform for application behavior: inspect proposed changes before applying them, with the ability to compare competing approaches along the way.

Janus coordinates experiments against application-owned state. It gives alternatives a common starting point, records evidence and lets you explicitly commit a selected change. If the state changes in the meantime, Janus can refuse a stale decision. If confirmation is lost, recover the original receipt rather than guessing whether you should retry.

**[Documentation](https://janus-portal-docs.vercel.app/janus/quickstart/) · [Compose guide](COMPOSE.md) · [Application integration](CLIENTS.md) · [Read the essay](https://gavinbintz.dev/blog/what-if-we-could-branch-running-software/)**

Build native programs with [Portal](https://github.com/BintzGavin/portal), the companion systems language designed for agent-driven development. Janus also works with existing applications written in other languages.

## Get started

On Linux, with Python 3.12+ and Node 24:

```sh
git clone https://github.com/BintzGavin/janus.git
cd janus
REPO="$(pwd)"
J="$REPO/sdk/janus"
WORK=$(mktemp -d)
cd "$WORK"
"$J" compose start json home
```

This creates a local energy planner and compares policies without applying a business change. Inspect a proposed change using the review ID and index returned by the command:

```sh
"$J" compose diff home/project.json REVIEW_ID INDEX
```

Try `"$J" compose start sqlite repairs` in a fresh directory for a SQLite-backed repair planner. The [Compose guide](COMPOSE.md) walks through editing policies, comparing outcomes, explicit approval, recovery and undo.

## How it works

Your application retains ownership of its data and business rules. A cooperating provider defines how to read the state and publish an accepted change with its decision receipt. Janus manages the experiment lifecycle.

- **Compare:** run trusted policies on the same starting state and inspect their projected changes, metrics and constraints.
- **Decide:** explicitly choose an eligible result.
- **Recover:** use the original owner and request key to resolve an uncertain outcome. Reverse supported changes when the application permits it.

Use in-memory state, JSON documents, existing SQLite tables or your own synchronous/asynchronous storage callbacks. The [Git rollout example](examples/git-rollout/README.md) uses a local Git ref to atomically publish application configuration and its journal. The [custom storage guide](ASYNC-DOCUMENT.md) explains the transaction and concurrency contract.

## Use Janus in an existing application

JavaScript and Python clients can share registered application owners. Run the [cross-language example](qa/cross-client-source.py) for the compare, adopt, recover and undo lifecycle. The [durable decision journal](CLIENTS.md#durable-application-side-decision-intents-registered-projects) supports independently invoked UI and worker processes.

Native clients: [Rust](sdk/rust/README.md), [Portal](examples/portal-client/README.md), [Blood](sdk/blood/README.md) and [C/C++](BRIDGE.md). [TypeScript declarations](CLIENTS.md#typescript-from-a-source-checkout) are included with the JavaScript SDK. See the [Portal language guide](https://github.com/BintzGavin/portal/blob/main/kit/compiler/bundle/docs/PORTAL-GETTING-STARTED.md) for native application development.

### JavaScript

Build the source package from your checkout (requires npm and Node 24):

```sh
cd "$REPO"
OUT=$(mktemp -d)
npm pack --offline --ignore-scripts --pack-destination "$OUT"

# From your application's directory:
npm install --offline --ignore-scripts --no-audit --no-fund "$OUT"/*.tgz
```

```js
import { bindJson, bindSqliteDocument, client } from '@swirlcreative/janus'
```

### Python

With Python 3.12+, pip, setuptools 77+ and wheel installed:

```sh
cd "$REPO"
OUT=$(mktemp -d)
python3 -m pip wheel --no-index --no-deps --no-build-isolation --wheel-dir "$OUT" .

# In your application's Python environment:
python -m pip install --no-index --no-deps "$OUT"/swirlcreative_janus_source-*.whl
```

```python
from swirlcreative_janus_source import janus
```

The [Python client guide](CLIENTS.md#install-the-python-source-sdk) covers source packaging and supported environments. These commands install from the checkout without contacting a package registry.

## Janus + Portal

Use [Portal](https://github.com/BintzGavin/portal) to build efficient native programs, with compiler tools that help agents identify the impact of changes and run relevant checks. Use Janus to compare how competing approaches affect application state before choosing one. The [Portal client example](examples/portal-client/README.md) shows the two working together.

[Portal documentation](https://janus-portal-docs.vercel.app/portal/quickstart/) · [Portal repository](https://github.com/BintzGavin/portal) · [Janus documentation](https://janus-portal-docs.vercel.app/janus/quickstart/)

## Documentation

- [Compose policy experiments](COMPOSE.md), [inline source](COMPOSE-INLINE.md) and [CLI stdin](COMPOSE-STDIN.md)
- [Application clients](CLIENTS.md) and [asynchronous storage adapters](ASYNC-DOCUMENT.md)
- [Cross-language saved decisions](CROSS-JSON-DECISIONS.md), [resident local transport](RESIDENT-STDIO.md) and [native clients](BRIDGE.md)
- [Optional sparse storage](KEYS.md) and [installation and release notes](RELEASES.md)

Janus is independent of the PyPI `janus` queue package and the Janus reversible programming language.

## License

[Apache 2.0](LICENSE).
