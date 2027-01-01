# Java work-order owner

A small synthetic local work-order planner, with one actual Java-owned file
holding state and Janus's decision journal in the same generation. Node/Python
Janus clients can compare assignment plans without changing work orders and
explicitly adopt or undo one. This example is not a Java client SDK.

From repository root, with Java 21:

```sh
mkdir -p /tmp/janus-java-classes
javac -d /tmp/janus-java-classes sdk/java/src/janus/storage/*.java examples/java-workorders/WorkOrders.java
WORK=$(mktemp -d)
java -cp /tmp/janus-java-classes WorkOrders "$WORK/workorders.json" init
```

Use the absolute Java executable and the argument vector
`["-cp", "/tmp/janus-java-classes", "WorkOrders", "$WORK/workorders.json", "normal"]`
with the existing Node `executableDocumentStore` or Python
`ExecutableDocumentStore`. Pass the actual expanded path, not the literal
shell variable. A real offline exercise of both installed source packages is:

```sh
python3 -BS qa/java-owner/package.py
```

The example is scoped to one dedicated trusted regular file in an
application-controlled directory on a local Linux filesystem with POSIX
locking, atomic same-directory replacement and directory fsync. All writers
must cooperate using the **same Java lock file**; do not edit the file directly
or assume this lock interoperates with arbitrary external flock users.
State and decision metadata publish together under the lock, with a synced
temporary file, atomic move (no non-atomic fallback), then directory sync.
An unconfirmed result after replacement must be recovered using Janus's
original owner and request key, not automatically retried. There is no
remote/distributed filesystem, power-loss simulation, ACL, arbitrary external
writer, database migration or production deployment guarantee.

The synthetic `edit` command acts as an independent cooperative owner writer
without bumping revision; a stale decision is refused by exact state CAS.
The `after` mode deliberately kills the process after a successful state
change is published, before the response; it is test-only. No personal data
or real work orders are used in the example.
