# Call Janus from a native Portal program

The source module `sdk/janus.portal` calls the same registered-project SDK as Python and JavaScript. It uses Portal's synchronous child I/O to send one bounded JSON request to `janus stream TARGET PINNED_OWNER`; the child replies from the owning project. This is a simple language-native integration path, not the persistent native Pipe client.

From the Janus clone root with a trusted Portal 1.22.0-rc.3 source installation, build the example:

```sh
P=/absolute/path/to/current/bin/portal
REPO="$PWD"
WORK=$(mktemp -d)
"$P" compiler --edition graph-v1 build "$REPO/examples/portal-client/main.portal" \
  --source-root "$REPO" -o "$WORK/janus-portal"
```

Use a trusted enrolled project descriptor and independently saved owner:

```sh
"$WORK/janus-portal" "$REPO/sdk/janus" "$TARGET" "$OWNER" '{"op":"state","args":[]}'
```

In your own Portal program, import the module from a project-local source path and call `janus::call(launcher,target,owner,request)`. The result is the returned JSON value as a string, or an explicit error. Decode it to your application's typed records as appropriate. Each request starts one SDK process, with a five-second deadline and a 1 MiB input/output limit; it is not a retained high-throughput stream or an arbitrary process sandbox. The trusted launcher and target paths must be absolute. Portal's child environment uses a limited PATH, so ensure its Python and Node executables are reachable from an authorized launcher. Do not place credentials in the launcher.

Use the existing client guide for operation shapes and explicit approval:

- Before approval or reversal, persist the original owner, review ID, selected index (approval) and unique request key in your application.
- If the response is unconfirmed, do not resend the mutation. Recover using the recorded owner, review, action and key. An SDK error may still leave the outcome uncertain.
- Reverse only with a separately approved new key referencing the original approval.

## Reproduce the native qualification

```sh
python3 -BS qa/portal-source.py "$P"
```

The test builds this source in a disposable directory, registers one Python-owned SQLite and one Node-owned JSON app, compares and adopts fixture choices, reads exact receipts in Portal and Python, and reverses them. It creates a genuine lost-reply test by allowing one fixture mutation to commit and withholding its reply; separate recovery verifies exactly one revision advance. The test also checks a mismatched owner and refusal of an unkeyed mutation. Its temporary JSON app launcher selects the already installed Node executable explicitly because the compiler's child environment is minimal. No prebuilt adapter or service socket is used, and no production data is touched.

This was run with Portal RC3, GCC, Linux GNU, Python 3.12 and Node 24; this does not qualify arbitrary service transports, other operating systems, or external effects.

For a native typed workflow without hand-built request envelopes, see [typed Portal and Blood decision helpers](../../NATIVE-TYPED.md). The raw `call` API remains supported. The new typed helpers have native qualification on RC18 and installed public RC22; the historical RC3 compiler was not retested.
