# Janus

An application execution layer for comparing alternatives before committing a state change.

Git lets you branch code. Janus aims to make it possible to explore what different implementations would do to the same application-owned state.

The application keeps its business logic and storage. Janus coordinates proposals and comparisons through cooperating providers, records the selected result, and provides a way to recover or reverse supported decisions. This is distinct from automatically snapshotting arbitrary processes or storage.

Janus is language-independent. [Portal](https://github.com/BintzGavin/portal) is its companion native systems language, not a prerequisite.

Source-release preparation is underway.
