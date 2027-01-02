# Installation and release notes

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

See the [integrated source qualification](qa/source-release-rc16.json) and [client guide](CLIENTS.md) for exact compatibility and recorded installation evidence.

For long-lived direct-owner Compose journals, [explicit review compaction](ASYNC-DOCUMENT.md#compacting-a-long-lived-review-journal) keeps an active suffix and currently undoable actions while preserving original review and receipt identities in caller-owned immutable storage. See [qualification](qa/review-archive-qualification.json) for the measured wire-limit recovery and tested scope.

The source-only Blood SDK includes a [saved Compose decision consumer](sdk/blood/README.md#consume-an-existing-saved-compose-decision), using the existing trusted bridge. See [actual native interoperability qualification](qa/blood-saved-compose-qualification.json).
