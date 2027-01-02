# Synthetic Java resident client

This application compares three synthetic repair-slot assignments, explicitly
chooses a nonwinner (index 0), and durably saves the target, original owner,
review including its immutable full evidence, selected index and separate keys to a new local intent file before
the mutation. A separate invocation with `reverse` recovers the original
adoption and requests an explicit undo. It never automatically resends an
uncertain write. The fixture choices are not application-independent policy
or approval guidance.

Run the complete disposable native proof from the clone root:

```sh
python3 -BS qa/java-resident/lifecycle.py
```

This uses the real existing registered local JSON/SQLite fixture applications
and the trusted resident supervisor, builds Java through the installed compiler,
and tests corrupted displayed quotes/inputs/winner before dispatch, separate
process evidence restoration, malformed postcommit replies and original-key recovery.
There are no sockets or services to start. Scratch data is synthetic.

To use the sample with a compatible **disposable** registered repair fixture,
build the SDK and app using Java 21:

```sh
REPO="$PWD"
WORK=$(mktemp -d)
mkdir "$WORK/classes"
javac -d "$WORK/classes" sdk/java/src/janus/storage/Json.java sdk/java/src/janus/client/ResidentSession.java examples/java-resident/ResidentApp.java
```

Create a trusted absolute launcher script for your Java executable which
passes the actual target, owner and remaining supervisor-supplied arguments
to `java -cp "$WORK/classes" ResidentApp "$@"`. Within a dedicated application
directory, run the existing supervisor with absolute launcher, registered
target, pinned original owner, and app script, followed by `plan`, or
separately `reverse`. See [the resident transport guide](../../RESIDENT-STDIO.md).
A real app must provide its own durable intent store and explicit user
authorization. Never use the fixture's hard-coded choices or keys in real
data. The fixture's `prepare`, `adopt`, `missing`, `replay` and `read`
phases are just qualification controls.
