# Working on Janus

Janus coordinates explicit alternatives over application-owned state. Applications retain their own business logic and storage through cooperating providers.

Use the [canonical Janus source repository](https://github.com/BintzGavin/janus). The [PyPI `janus` queue library](https://pypi.org/project/janus/) and [Janus reversible language](https://topps.diku.dk/pirc/?id=janus) are separate projects.

## Run the source baseline

- Read [README](README.md), [Compose](COMPOSE.md), and [client guide](CLIENTS.md). From the clone root with Python 3.12+ and Node 24, run:
  ```sh
  sh qa/source-smoke.sh
  python3 -BS qa/cross-client-source.py
  ```
- Use disposable, trusted local fixtures. Both checks exercise actual applications and receipt recovery; the source-only route needs no native binaries or service socket.
- For additional providers see [LevelDB](KEYS.md) and [C client](BRIDGE.md). Keep optional dependency pins and tested platform requirements intact.

## Preserve the execution contract

- Compare proposed choices against the same revision and inspect the exact change. Apply only an explicitly approved choice. Record the original owner, review ID, index and unique operation key before a mutation.
- If a mutation response is lost or uncertain, stop writes. Recover the original operation by owner, review, action and key. Missing evidence is unknown, not proof of no commit. Do not automatically replay a mutation. Reverse a supported adoption only with explicit approval and a separate key referencing the original adoption.
- Add real application/entry tests and include matching receipts plus relevant before/after state. Preserve source, provider and runtime identities. Build/link success is separate from native service/transport qualification.
- Do not claim arbitrary process or storage snapshots, atomicity across independent providers, or automatic reversal of external effects.
