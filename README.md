# Janus

An application execution layer for comparing alternatives before committing a state change.

Git lets you branch code. Janus explores what different implementations would do to the same application-owned state. Your application keeps its data and business logic. Through a cooperating provider, Janus compares alternatives, records the choice you explicitly adopt, recovers its receipt and can reverse supported changes.

Use the [canonical Janus source repository](https://github.com/BintzGavin/janus). The [PyPI `janus` queue library](https://pypi.org/project/janus/) and [Janus reversible language](https://topps.diku.dk/pirc/?id=janus) are separate projects.

## Try a local policy experiment

Requirements: Linux, Python 3.12+ and Node 24. The core client runs from source and requires no native dependency installation. Clone this repository. From the clone root, set the absolute launcher path and create a scratch directory:

```sh
REPO="$(pwd)"
J="$REPO/sdk/janus"
WORK=$(mktemp -d)
cd "$WORK"
"$J" compose start json home
```

Janus creates a new local energy planner and compares several policies without applying any business change. The output contains the review ID, constraints, scores and winning eligible draft. Use the returned review ID and index to inspect the proposed change:

```sh
"$J" compose diff home/project.json REVIEW_ID INDEX
```

For a SQLite-backed repair planner instead, use `"$J" compose start sqlite repairs` in a fresh directory. [The Compose guide](COMPOSE.md) explains how to edit a policy, compare, explicitly approve, recover and undo the result. Use trusted local application data and code.

Run the checked-in disposable source smoke from any directory:

```sh
sh "$REPO/qa/source-smoke.sh"
```

It exercises comparison, approval, recovery and reversal for both Node JSON and SQLite, without network access or native binaries.

To integrate the SDK with a registered application, use the [Python and JavaScript client guide](CLIENTS.md). The checked-in cross-client exercise runs both real application models: Python prepares a review, Node explicitly adopts the fixture choice, Python recovers and reverses it, and Node independently recovers both receipts. For separately invoked UI and worker processes, the [durable decision journal](CLIENTS.md#durable-application-side-decision-intents-registered-projects) can use the same local SQLite file from Node or Python. [Cross-language qualification](qa/decision-intents-results.json) covers lost local confirmation, concurrent claims and explicit reversals.

```sh
python3 -BS "$REPO/qa/cross-client-source.py"
```

Both application views must return to their original values, apart from their advancing revisions. No native binaries or service socket are required. The [native Portal source client](examples/portal-client/README.md) supports the same registered applications via a bounded local SDK process, including lost-reply recovery. The [TypeScript client guide](CLIENTS.md#typescript-from-a-source-checkout) includes strict static checks and an executable typed source integration on Node 24. The [Rust path-dependency SDK](sdk/rust/README.md) is dependency-free and verified against both registered providers, including lost-reply recovery. The [Blood source SDK](sdk/blood/README.md) is a source workspace with native typed operations, verified against both registered providers and lost-reply recovery. The [native C source client](BRIDGE.md#use-an-existing-native-c-application-without-a-service-socket) can use the same supervised local registered providers without a service socket. [Actual C release qualification](qa/native-c-resident-results.json) covers real application lifecycle, receipt correlation, timeout and original-owner recovery. The [C++17 resident source SDK](BRIDGE.md) adds a move-only RAII session and owning replies on that unchanged C bridge. [Native qualification](qa/native-cpp-resident-results.json) covers both registered application stores and exact separate recovery.

## Install the JavaScript SDK into an existing project

You can package this exact checkout and install it without contacting a registry. Requires Node 24, npm and Python 3.12+ for the CLI and Python-owned applications, on trusted local Linux.

```sh
# From the cloned Janus repository:
OUT=$(mktemp -d)
npm pack --offline --ignore-scripts --pack-destination "$OUT"

# From your application directory:
npm install --offline --ignore-scripts --no-audit --no-fund \
  "$OUT/swirlcreative-janus-0.2.0-rc.16.tgz"
./node_modules/.bin/janus version
```

Then use `import {bindJson, bindSqliteDocument, client} from '@swirlcreative/janus'` in an ESM module. The adjacent TypeScript declarations are included. The source package has no npm runtime dependencies or install scripts; the optional LevelDB route still needs a separately installed compatible driver. This is a local private package manifest, not a registry release. See the [JavaScript client guide](CLIENTS.md) and the [offline package install check](qa/npm-source.py).

## Install the Python SDK into an existing project

The pure-source wheel has a distinct local distribution name, `swirlcreative-janus-source`, and an isolated import namespace. With Python 3.12+, pip, setuptools 77+ and wheel already installed, build without contacting an index:

```sh
# In the cloned repository:
OUT=$(mktemp -d)
python3 -m pip wheel --no-index --no-deps --no-build-isolation --wheel-dir "$OUT" .

# In your application's Python environment:
python -m pip install --no-index --no-deps "$OUT"/swirlcreative_janus_source-0.2.0rc16-*.whl
```

```python
from swirlcreative_janus_source import janus
print(janus.VERSION)
```

Native Python document and SQLite applications run directly in-process, including the [normalized SQLite projection adapter](CLIENTS.md#normalized-application-tables-python-sqlite) with the existing application rows and shared decision journal. The bundled JavaScript sources and Node 24 on PATH support registered JavaScript owners and JSON Compose. The wheel is local source packaging for Linux, not a published registry package or portable native binary. Existing source-checkout imports still work. See [the installed Python client](CLIENTS.md#install-the-python-source-sdk) and [fresh-environment qualification](qa/python-source-package.py).

The previous RC14 source package passed fresh consumer environments under CPython 3.12.16 and 3.13.5 on Linux x86-64 with Node 24.24.0. Both ran the two registered cross-language owners, direct JSON and SQLite document providers, JSON Compose and parallel SQLite Compose, with no top-level module collision. Reproduce with an existing target interpreter (the invoking Python needs the build tools):

```sh
python3 -B qa/python-source-package.py --python /path/to/python3.13
```

The test builds using the invoking interpreter and installs into a fresh environment for the given target; no registry or package index is contacted.

## Compare inside existing application state

The JavaScript Compose subpath now exposes process-lifetime `memorySession(initial)`, application-owned `sqliteDocumentSession(db,options)`, and `documentSession(storage,options)` for cooperating isolated reads and atomic state/receipt replacement. The existing regular-file session and relational SQLite Compose profile remain available. All JSON document sessions use the same exact policy engine and explicit review, approval, recovery and reversal. The [application-owned Git rollout example](examples/git-rollout/README.md) demonstrates a different local storage model: atomically publish an ordinary configuration and its decision journal in one Git ref update, with actual conflict and lost-reply recovery. It uses no remote or database server.

Try the [repair queue application](examples/repair-queue) and [four-provider qualification](qa/compose-document-backends.mjs). Memory sessions do not survive process exit. Custom storage must supply its own concurrency and durability semantics.

## Source and releases

RC16 is a source release: the local npm and Python packages, Rust path crates,
and native source clients use this checkout. The historical RC14 private
JanusLocal ZIP, .pyz installer, optional Pipe/C binaries and their tools/
pin files remain distinct and unchanged. Follow their own extracted release
instructions. No RC16 full binary installer or registry publication is implied.
Use matching CLI and SDK versions within one running session; stop writers
and recover the original keyed receipt before switching source versions.


This repository includes the source implementation and tests. Optional compiled Pipe and C client artifacts and the separately installed Python wheel are not bundled in this source checkout. To compile the C11-compatible client yourself, see [Building the native client](BRIDGE.md). The source-only path above does not need them. The [optional LevelDB provider and sparse Compose source path](KEYS.md) require an independently installed `classic-level` driver, pinned to a specific Linux/Node build; the optional Peer service is a supervised loopback route. These do not give Compose automatic access to arbitrary storage or external effects.

Janus is language-independent. [Portal](https://github.com/BintzGavin/portal) is its companion native systems language, not a prerequisite.

For a Python application that consumes a Node-prepared decision on the same cooperating JSON document, see [cross-language saved decisions](CROSS-JSON-DECISIONS.md).
