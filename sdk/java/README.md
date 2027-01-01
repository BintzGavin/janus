# Java application-owned executable storage

The dependency-free Java 21 source adapter is for an application which owns
its state and writes. It implements the **producer** side of Janus's existing
executable storage contract. It is not a Java Compose client or policy engine.
Existing Node or Python Janus clients compare, decide and recover through it.
No Java package registry or compiled distribution is required.

Compile along with your application's code:

```sh
mkdir -p classes
javac -d classes sdk/java/src/janus/storage/*.java MyOwner.java
```

Implement `StorageFrame.Owner`:

```java
StorageFrame.serve(System.in, System.out, new StorageFrame.Owner() {
    public Map<String,Object> read() throws Exception {
        return readMyApplicationSnapshot();
    }
    public boolean commit(Map<String,Object> prior, Map<String,Object> next)
            throws Exception {
        return compareAndSwapMyApplicationSnapshot(prior, next);
    }
});
```

A snapshot has an object-valued `state` and optional object-valued `meta`.
Replacements require both. Preserve any application token that the adapter
needs for CAS; never blindly overwrite from `next`. The handler invokes
application callbacks only after one complete bounded UTF-8 LF request and
EOF. It emits one bounded JSON result frame on success. A false CAS result means
the application definitely declined the write. Throw on failures, including
uncertain publication; exit without a success acknowledgement. The handler
does not retry, authorize, schedule, or manage transactions.

The JSON subset uses string-keyed maps, lists, strings, booleans, null and
a deliberately conservative portable numeric subset. Parsed numbers are normalized
`BigDecimal` values; object order is not identity. Integer JSON output stays
integer syntax. The reader rejects duplicate decoded keys, malformed UTF-8,
unpaired UTF-16, signed/underflowed negative zero, unsafe integer-valued
numbers, decimal spellings that cannot round-trip through the JavaScript
numeric model, subnormal magnitudes (including 5e-324), and malformed JSON.
Callback outputs may use BigDecimal, Byte, Short, Integer, Long or Double;
Float is rejected rather than silently changing its widened binary value.
Output maps with duplicate String-content keys (even if a Java map compares
keys by identity) are rejected before any response bytes are emitted. For bounded parsing, at most 128 container
levels and 128 characters per numeric token are supported, in addition to
the 8 MiB frame limit. Janus's existing document and engine contracts can
impose stricter limits (for example, integer-only state and ASCII field names).
Use strings for wider exact numeric identities. The adapter is not a general
JSON library or a security boundary for untrusted callback code.

The application owns its executable's path, authorization, stdout discipline,
atomic state+journal CAS and durability. No shell, network, external service
or new credentials are needed. See the synthetic [work-order app](../../examples/java-workorders/README.md)
and the offline installed-consumer test.
