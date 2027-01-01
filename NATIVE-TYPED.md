# Native typed decision workflow (Portal and Blood)

The registered local SDK supports real JSON and relational SQLite application owners. Native callers need not construct the common request envelope or unpack review and receipt fields manually. The new source helpers are additive to the existing Portal raw `call` function and Blood raw client methods. Application choices, quotes, and state remain the application's own JSON schema.

## Portal

Import `sdk/janus.portal` from your native project:

```portal
use "janus.portal" as janus;
fn compare(client:janus::Client, choices_json:str)->result<janus::Review>{
 return janus::review(client,choices_json,"fulfill","max");
}
```

Construct a client using `janus::client(absolute_launcher, absolute_target, original_owner)`. A review has common typed fields: `id`, `revision`, `status`, `metric`, `order`, `quote_count`, `winner`, `selected`, `receipt_id`, and `raw_json`. The nullable winner/selected indices use `-1`; an absent receipt ID is an empty string. Access application metrics and boolean flags using `janus::quote_value(review,index,field)` and `janus::quote_flag(review,index,field)`, or decode the full raw JSON. `review` takes the application's choices as JSON and validates the order string, constructing the protocol request itself.

```portal
// Separately authorized choice; the application retains the original ID/key.
let accepted:janus::Review=janus::approve(client,review.id,chosen_index,approval_key)?;
let receipt:janus::Receipt=janus::recover(client,review.id,"adopt",approval_key)?;
```

The application may decode `receipt.state_json` with its own typed domain record. A receipt also exposes `id`, `key`, `base`, `parent` (empty for adoption), `input_json`, `quote_json`, and `raw_json`. `inspect`, `resume`, and `undo` return typed review cards; `state` and `history` return application/native JSON text. Use a fresh reversal key and original approval key for `undo`, then `recover(...,"undo",reversal_key)`.

## Blood

The existing local `janus_local` package exposes typed variants of its native client methods, while the original methods still return JSON text.

```blood
let review = client.review_typed(choices_json, "fulfill", janus_local.Order.Max)?;
if review.winner is Option.Some(index) {
    let value = review.quote_value(index, "fulfill")?;
    let eligible = review.quote_flag(index, "ok")?;
    // Present the choice for review; do not automatically adopt it.
};
```

Use `approve_typed(review_id,chosen_index,approval_key)`, `undo_typed(review_id,reversal_key,approval_key)`, or `recover_typed(review_id,janus_local.Action.Adopt,approval_key)` (and `.Undo`). The typed record includes the same common review/receipt fields as Portal, with `Option<u64>` for winner and selected indices and `Option<str>` for optional receipt/parent IDs. Blood retains the raw client's compact one-line JSON alternatives requirement. The local package declares only its existing process capability; no registry dependency was added.

## Explicit decisions and uncertainty

A review is not an approval. The application must decide whether to adopt a saved eligible choice and durably retain its original owner, review ID, selected index and request key before mutation. Approving or reversing returns the current recorded review card. A keyed reapproval after a recorded reversal can legitimately report the reversed status and latest receipt ID. Use action-specific recovery with the original request key to obtain the exact adoption or reversal receipt.

The typed helpers validate common response shape and operation identity/index/status correlation before treating a response as usable. Current ordinary prepared/adopted/reversed review cards are supported; use the raw API for historical archive summaries or other provider-specific shapes. A malformed or mismatched reply is unconfirmed, even if the application might already have committed. Do not automatically repeat a mutation; reconnect to the same original owner and recover with the original key. Values and application-specific data are from the existing trusted SDK; the helpers are not database or external-action authorization, a policy sandbox, or an independent receipt authentication system.

## Actual native application

`examples/native-warehouse` implements the same stock allocation app with Node-owned JSON and Python-owned normalized SQLite. Portal's `client.portal` and the Blood workspace's `warehouse` member run both typed and existing raw integrations. The checked fixture starts with 12 available units, compares requests of 3, 7 and 13, chooses the eligible 7-unit/$21 proposal explicitly, validates the exact receipt against native Python recovery, and reverses to the initial stock. It also checks no winner, wrong owner/key, ineligible choice, real committed-but-lost adoption and reversal replies, and malformed/mismatched responses.

```sh
python3 -BS qa/native-typed-warehouse.py \
  --portal /absolute/path/to/portal \
  --blood /absolute/path/to/blood \
  --clang-dir /absolute/path/to/clang/bin
```

The test compiles each native application from a fresh minimal source checkout using existing local toolchains (Portal 1.22.0-rc.18 graph-v1, Blood 0.0.28, Clang 19 on Linux), with no third-party package dependency. The measured domain caller glue for the fixture is 1,282 bytes/17 nonblank lines (Portal typed) vs 2,706/49 (raw), and 1,301/24 (Blood typed) vs 1,607/28 (raw). These compare only application caller code, not the total SDK library; both paths execute ten actual SDK child launches for the same normal lifecycle. No latency or token-efficiency advantage is claimed. The same native Portal typed/raw workflows also ran on the installed public Portal 1.22.0-rc.22 against both actual providers. The historical RC3 raw SDK compiler was not retested. This is source-checkout support, not a binary, npm or Python-wheel native toolchain publication. The existing process-per-operation transport remains unchanged.

For repeated Blood operations, the opt-in resident source package uses the
same typed response checks and preserves the original one-shot API.
See [typed Blood resident sessions](RESIDENT-STDIO.md#typed-blood-sessions).

## Native Portal saved Compose decisions

The registered client above is unchanged. A different native source module,
`sdk/janus_compose_decision.portal`, opens an **existing** JSON Compose owner
through a trusted application executable or HTTP endpoint using the Python
saved-decision consumer. The native application does not execute policy
source, run a comparison, enroll an owner or import somebody else's receipts.
Use Node to evaluate trusted policies and prepare the review; save the original
owner, then inspect and explicitly select an eligible saved index from the
native application.

The source launcher accepts a trusted absolute configuration file and original
owner through the distinct `compose-decision` command. Example configuration:

```json
{"schema":"janus.compose-decision/1","transport":"executable","executable":"/absolute/app-storage","args":["--resource","library-east"],"timeoutMs":1500}
```

For a trusted HTTP endpoint use transport `http`, `endpoint`, optional explicit
`headers`, `timeoutMs` and `caFile` instead. Use the same configured application
owner, isolated snapshot and atomic CAS as the existing
[Python executable/HTTP storage adapters](ASYNC-DOCUMENT.md).
Keep configuration files private when they contain application credentials.
No shell, redirect, automatic retry or new transport is introduced.

Import the new source alongside `janus.portal`:

```portal
use "janus_compose_decision.portal" as compose;
use "janus.portal" as janus;
fn main()->i64{
 let c:compose::Client=value(compose::client(arg(1),arg(2),arg(3)));
 let r:janus::Review=value(compose::inspect(c,arg(4)));
 print_i64(r.winner);
 return 0;
}
```

Supply the absolute Janus source launcher, config path, original owner and
review ID. `state` and `evidence` return application JSON; `inspect` returns
a typed compact review retaining its pin and quote fields. Only
`approve(c,id,index,key)` applies a saved choice, returning a typed receipt.
`recover(c,id,action,key)` returns a matching receipt, and
`undo(c,id,reversal_key,approval_key,approval_receipt_id)` confirms the expected
original adoption receipt before dispatching the reversal. Retain the original
owner, review, selected index, request key and adoption receipt ID in application
storage. Read-only inspection is not approval. Native result errors, output
limits, missing replies or possible committed mutations mean that confirmation
is unavailable; recover by the original key before making another decision.

The bridge reads one bounded JSON request and EOF and returns one owner- and
operation-correlated JSON response. Input/output frames are capped at 1 MiB,
including newline; the configuration limit is 64 KiB. The bridge's total
operation deadline is 3.5 seconds and the native process deadline is five
seconds; OS startup, cleanup and independently supervised application
processes can exceed either. Use responsive cooperating applications; a lost
reply is uncertain even when the deadline was caused by cleanup. Trusted
children must not detach arbitrarily. This is not a generic shell, server,
arbitrary external storage grant or independent receipt authentication.
Use the native module and explicit launcher from source or offline npm
installation. The source wheel includes the Portal module and Python CLI;
an existing trusted launcher may delegate `compose-decision CONFIG OWNER`
to `python -m swirlcreative_janus_source.janus_compose_decision_cli CONFIG OWNER`.

Run the actual library fixture using existing local compilers:

```sh
python3 -BS qa/native-compose-decision.py --portal /absolute/path/to/portal
python3 -B qa/native-compose-decision-package.py --portal /absolute/path/to/portal
```

The native application inspects a Node-evaluated review, chooses a nonwinner,
uses the exact owner and original key, refuses wrong receipt parent before
mutating, recovers a real postcommit lost response, and reverses while
preserving unrelated rows. The same native client consumes a local HTTP
application's saved decision.
