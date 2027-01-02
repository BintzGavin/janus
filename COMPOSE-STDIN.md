# Send trusted Compose source through the CLI

For an existing enrolled JSON Compose project, command-line agents can pass a direct source plan on standard input. The project descriptor and its original owner remain the same. There is no new enrollment, provider, review format or authorization mechanism.

```sh
janus compose compare /path/to/project.json --stdin --full <<'JSON'
{
  "schema": "compose.json/1",
  "write": "inventory",
  "metric": "remaining",
  "order": "max",
  "score": "export default s => ({remaining: s.inventory.stock})",
  "policies": {
    "restock": "export default s => ({stock: s.inventory.stock + 4})",
    "reserve": "export default s => ({stock: Math.max(0, s.inventory.stock - 2)})"
  }
}
JSON
```

In this object, `score` and `policies` are complete trusted JavaScript module **source strings**, not module paths. Declaration order determines the usual single and ordered-pair alternatives; explicit `routes`, integer `maximum` and boolean `prefixReuse` work as before. Use `--fresh` to skip previous whole-route reuse. Without `--stdin`, the command still reads the descriptor's existing plan file. With it, the old plan file and policy files need not be present.

## Compare concrete JSON drafts

An existing JSON project also accepts named data proposals. For example, use
the same inventory application's field and trusted score:

```sh
janus compose compare /path/to/project.json --stdin --full <<'JSON'
{
  "schema":"compose.json/1",
  "write":"inventory",
  "metric":"remaining",
  "order":"max",
  "score":"export default s => ({remaining:s.inventory.stock})",
  "drafts":{"careful":{"stock":16},"larger":{"stock":20}}
}
JSON
```

There is one alternative per named draft, plus current. Use complete JSON
replacement values, not code strings or patches. Do not combine `drafts`
with `policies`, `routes` or `prefixReuse`. The application still chooses
the trusted executable score and controls authorization. The ordinary explicit
approval and original-key recovery commands remain the same. See
[the inline data guide](COMPOSE-INLINE.md#compare-concrete-json-drafts).

## Extend with a new source

```sh
janus compose extend /path/to/project.json REVIEW_ID INDEX --stdin --full <<'JSON'
{
  "routes": [["balance"]],
  "policySources": {
    "balance": "export default s => ({stock: Math.min(s.inventory.stock, 20)})"
  }
}
JSON
```

Standard input accepts a suffix-route array (for existing saved policies) or an object containing exactly `routes` and `policySources` (for newly named source). It does not accept the path-based `policies` form; use the existing filename argument for a file-based suffix request. The CLI retains the existing legacy suffix transport's sorted new-policy-name order, so multiple new inline sources match the exact equivalent file extension even when their input names are not alphabetical. Suffix-route arrays keep their explicit order. For initial comparisons, the CLI preserves the plan's policy declaration order, including nonalphabetical names.

## Limits, decisions, and compatibility

* Standard input is accepted only by `compare` and `extend` on an existing JSON project, with a maximum of **240,000 raw UTF-8 bytes**. Close the input stream after the JSON document. Malformed JSON, invalid UTF-8, duplicate object keys, nonfinite values and excessive nesting are rejected. Existing evidence limits also apply. The relational SQLite profile retains its existing file API.
* Source is still trusted deterministic local JavaScript. Parsing limits do not sandbox or authorize generated code. The same existing SDK evaluates the source, retains exact code in evidence, and requires matching live state before any subsequent approval.
* Identical direct and legacy file requests with the same source, route/declaration order, state and runtime produce identical evidence pins and ordinary output. The evaluator remains byte-identical and previous stored decisions continue to replay. No source files are materialized for stdin input; normal state and journal writes remain.
* Neither command approves any decision. Use the unchanged explicit `janus compose approve PROJECT ID INDEX KEY` only after selecting and authorizing a saved eligible alternative. After an uncertain mutation, use the existing `recover` command with the original owner, review, action and key; do not resend automatically.

## Qualification

Run `python3 -BS qa/compose-stdin.py --prior /absolute/path/to/previous/sdk/janus` against an exact previous compatible checkout. The fixture runs an actual print-shop application, independently checks default and explicit route outcomes, compares old file and stdin pins, changes one source and checks route reuse, tests multi-source and array extension parity, removes all source files, and verifies ordinary prior-launcher replay, recovery and reversal. Invalid/oversized input and wrong-owner/SQLite controls do not publish a review.

The fixture measures five plan/module files totaling 1,252 bytes and three extension/module files totaling 692 bytes. Equivalent stdin inputs contain 1,224 and 684 serialized bytes, respectively, and create no plan/module files. These are fixture measurements, not claims about tokens, general latency, or journal/storage volume.
