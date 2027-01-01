# Optional Cargo dependencies

The default `janus-local` Rust crate has no registry dependencies. This
companion uses the official Cargo registry packages pinned in `Cargo.lock`.
The source checkout does not vendor those packages or their binaries.
Upstream notices and license texts accompany their respective packages.

The exact lockfile package metadata lists:

| Dependency | Version | Declared license |
| --- | --- | --- |
| serde | 1.0.230 | MIT OR Apache-2.0 |
| serde_json | 1.0.158 | MIT OR Apache-2.0 |
| serde_core | 1.0.230 | MIT OR Apache-2.0 |
| serde_derive | 1.0.230 | MIT OR Apache-2.0 |
| itoa | 1.0.19 | MIT OR Apache-2.0 |
| memchr | 2.8.4 | Unlicense OR MIT |
| proc-macro2 | 1.0.113 | MIT OR Apache-2.0 |
| quote | 1.0.47 | MIT OR Apache-2.0 |
| syn | 3.0.15 | MIT OR Apache-2.0 |
| unicode-ident | 1.0.27 | (MIT OR Apache-2.0) AND Unicode-3.0 |
| zmij | 1.0.23 | MIT |

Some entries are optional resolver dependencies rather than linked code.
A distributor of generated binaries is responsible for the licenses that
apply to its actual linked dependency graph.
