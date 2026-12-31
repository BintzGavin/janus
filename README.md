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

To integrate the SDK with a registered application, use the [Python and JavaScript client guide](CLIENTS.md). The checked-in cross-client exercise runs both real application models: Python prepares a review, Node explicitly adopts the fixture choice, Python recovers and reverses it, and Node independently recovers both receipts.

```sh
python3 -BS "$REPO/qa/cross-client-source.py"
```

Both application views must return to their original values, apart from their advancing revisions. No native binaries or service socket are required. The [native Portal source client](examples/portal-client/README.md) supports the same registered applications via a bounded local SDK process, including lost-reply recovery. The [TypeScript client guide](CLIENTS.md#typescript-from-a-source-checkout) includes strict static checks and an executable typed source integration on Node 24. The [Rust path-dependency SDK](sdk/rust/README.md) is dependency-free and verified against both registered providers, including lost-reply recovery. The [Blood source SDK](sdk/blood/README.md) is a source workspace with native typed operations, verified against both registered providers and lost-reply recovery.

## Source and releases

This repository includes the source implementation and tests. Optional compiled Pipe and C client artifacts and the separately installed Python wheel are not bundled in this source checkout. To compile the C11-compatible client yourself, see [Building the native client](BRIDGE.md). The source-only path above does not need them. The [optional LevelDB provider and sparse Compose source path](KEYS.md) require an independently installed `classic-level` driver, pinned to a specific Linux/Node build; the optional Peer service is a supervised loopback route. These do not give Compose automatic access to arbitrary storage or external effects.

Janus is language-independent. [Portal](https://github.com/BintzGavin/portal) is its companion native systems language, not a prerequisite.
