# Application-owned Git rollout configuration

An application that already versions configuration in Git can use Janus without creating a database or changing its working tree. This cooperating sample uses a dedicated local bare repository and the direct `refs/heads/rollout-config` ref. Its exact commit tree has `config.json` (application state including the revision) and, after enrollment, `janus.json` (owner and decision journal). Both are ordinary canonical JSON blobs, readable through native `git show refs/heads/rollout-config:config.json` and `git log refs/heads/rollout-config`. The adapter reads the immutable commit ID and its two blobs, prepares a new commit, then atomically publishes that exact old→new commit with `git update-ref --no-deref`. A separate cooperating ordinary writer uses the same compare-and-swap. No working tree, index, external network or remote update occurs.

```js
import {openGitStore} from './store.mjs'
import {asyncDocumentSession} from '../../sdk/janus_compose.mjs'
// First create a new dedicated local bare repo using git init --bare PATH.
const store = await openGitStore(PATH)
// Only on first initialization of a new direct ref:
// await store.initialize({revision:0,rollout:{percent:5,workers:2},dailyRequests:10000,region:'east'})
const session = await asyncDocumentSession(store, {create:true}) // first enrollment only
const originalOwner = session.owner // retain independently
const review = await session.compare(trustedInlinePlanOrFilename)
// Examine alternatives; only an explicit authorization changes rollout configuration:
// const receipt = await session.approve(review.id, chosenIndex, approvalKey)
session.close()
// On restart reopen the original repo/ref with saved owner:
// const s = await asyncDocumentSession(await openGitStore(PATH), {owner:originalOwner})
// const exactReceipt = await s.recover(reviewId, 'adopt', approvalKey)
// const reversal = await s.undo(reviewId, newUndoKey, approvalKey)
```

Run `node qa/git-rollout.mjs` and `node qa/git-rollout-controls.mjs` from the source checkout (Git 2.56.1, Node 24.24.0 were exercised). The second test uses a different quota application in a SHA-256 object-format repository and checks stale CAS, wrong owner, malformed trees and symbolic-ref refusal. The disposable test compares three canary rollout configurations under a capacity-cost ceiling, independently checks matching memory evidence, then explicitly adopts a nonwinner. A second independent Git writer advances the real ref before the initial adoption's CAS, so the stale mutation cannot publish. A newly compared decision is committed in a worker that exits before replying; reopen the original owner and recover its original keyed receipt, then explicitly reverse it. Native Git object/log reads prove that configuration and metadata changed in the same commits, and an unrelated ref stays intact. There is no actual deployment/traffic change in this example.

Use trusted stable local Git, its files-ref backend and cooperating branch writers. Keep the application ref direct; do not force-push, reset, edit symrefs, reuse old ref identities, mix unrelated tree entries or rewrite history. The direct-ref check is not an atomic ref-kind lock against a concurrent administrator changing that ref into an alias. The adapter bounds each canonical JSON blob and Git subprocess output at 8 MiB and each call to 15 seconds; existing Janus evidence limits may be tighter. A known compare-and-swap refusal returns false; other process/ref failures are conservatively uncertain. Preserve the original repo/ref, owner, review ID and keys. A committed receipt's history is durable according to Git/filesystem configuration, not a new power-loss guarantee. Failed CAS may leave unreachable Git objects; normal Git storage/GC rules apply. Git history retains configuration and journal content, so don't place secrets there. No remote synchronization, distributed consensus or atomicity, general conflict merge, unauthorized checkout edits, or reversal of external effects is provided. The adapter is a source example, not a bundled Git library or universal storage driver.
