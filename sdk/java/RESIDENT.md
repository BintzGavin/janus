# Java 21 resident consumer

A dependency-free Java typed client for the existing trusted Linux Janus
resident supervisor, separate from the [Java storage owner](README.md).
The application uses one bounded serial connection to a registered owner.
It does not start or authenticate a service, execute policy code itself, or
automatically choose the winning alternative.

Build from the checkout (no network or registry):

```sh
mkdir -p classes
javac -d classes sdk/java/src/janus/storage/Json.java sdk/java/src/janus/client/ResidentSession.java MyApp.java
```

Inside your Java application, use the actual target and independently pinned
original owner supplied by the supervisor:

```java
try (var janus = ResidentSession.open(System.in, System.out, target, originalOwner)) {
    var review = janus.review(
        List.of(Map.of("hours", 3), Map.of("hours", 7)),
        "scheduled", ResidentSession.Order.MAX);
    // Show the review, then persist the explicit human-approved selection,
    // target, original owner, full review.raw() evidence and unique request key in your app.
    // Only then: var receipt = janus.approve(review, chosenIndex, approvalKey);
}
```

The API includes typed Review/Receipt records and raw owning JSON state/history.
A review is shown only after its returned card matches an original-owner
inspection, including the exact submitted input alternatives, metric, order,
quotes and winner. Resume and inspect independently confirm the complete
inspected evidence before returning it. Review lists/maps are recursively
immutable. Approval requires that same displayed Review, never only an ID
and index, and re-inspects it before any approval write. For a separately
opened session, recover the full previously confirmed evidence from the
application's durable intent and use `restoreReview(savedEvidence)` before
`approve(review, chosenIndex, approvalKey)`. Do not restore fresh replacement
evidence to authorize an earlier choice; re-review and seek fresh authorization
if anything changed. For a dispatched uncertain approval, recover the original
key rather than approve again.
Review, inspect, resume, approve and undo validate the returned decision shape.
A successful approval returns the original adoption receipt, correlated against
the exact selected index, current inspected original owner, external request
key, nested selection and receipt, and separate recover response. A reversed
approval is never returned as an adoption receipt. Reversal requires a fresh
reversal key, the original approval key and its confirmed receipt ID; the
recovered reversal must point to that original adoption. Use
`recoverAdoption(reviewId, approvalKey)` or
`recoverReversal(reviewId, reversalKey, originalAdoptionReceiptId)` after an
uncertain response. A missing receipt is not proof that a write didn't occur.

The request and reply limits come from the same supervisor (1 MiB request,
1 MiB minus the ready line for reply). The client expects the exact ready line,
strict UTF-8 single JSON result envelope, and rejects decoded duplicate keys,
malformed or oversized replies. The existing conservative JSON subset applies.
Local invalid arguments send no bytes. Every dispatched refusal, transport
or correlation fault retires the logical handle: stop writes, exit and
reopen with the original target/owner/key. No automatic resend, fallback,
or alternative owner. Never respond to uncertainty by reissuing a mutation.
Receipt/state/history maps are detached application-owned values; reviews
are immutable. None is independently authenticated provider data or human
authorization. Correlation detects inconsistent replies on a trusted
supervised connection, not a malicious owner consistently fabricating all
replies.

The client is serial and confined to one owning application thread. It does
not establish independent timeouts or supervise processes. Use the supplied
supervisor for startup, exchange and shutdown deadlines and process cleanup;
a direct arbitrary blocking pipe is not a supported transport. Closing the
logical session does not close System.in/out. Exit the application to give
the supervisor EOF. Stdout is reserved for protocol traffic.

The actual [synthetic resident application](../../examples/java-resident/README.md)
and `python3 -BS qa/java-resident/lifecycle.py` exercise registered JSON and
SQLite owners under the real supervisor, wrong owner, stale decisions,
corrupted review/resume/approval displays before dispatch, postcommit malformed
acknowledgements, original-key recovery and reversal.
This is source-only Linux/OpenJDK 21 qualification. No Java binary, package
registry, Java implementation of Janus policy evaluators, or socket/Windows
transport claim is included.
