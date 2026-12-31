#!/bin/sh
# Disposable source-only smoke. No network or optional native binaries.
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
j="$root/sdk/janus"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT HUP INT TERM
cd "$work"
for profile in json sqlite; do
  app="app-$profile"
  "$j" compose start "$profile" "$app" > "$profile-review.json"
  id=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["id"])' "$profile-review.json")
  winner=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["winner"])' "$profile-review.json")
  test "$winner" != none
  "$j" compose diff "$app/project.json" "$id" "$winner" > "$profile-diff.json"
  "$j" compose approve "$app/project.json" "$id" "$winner" approve-1 > "$profile-approved.json"
  "$j" compose recover "$app/project.json" "$id" adopt approve-1 > "$profile-recovered.json"
  "$j" compose undo "$app/project.json" "$id" undo-1 approve-1 > "$profile-undone.json"
  "$j" compose recover "$app/project.json" "$id" undo undo-1 > "$profile-undo-recover.json"
  python3 - "$profile" <<'PY'
import json,sys
p=sys.argv[1]
def read(s):
    with open(p+'-'+s+'.json') as f:return json.load(f)
assert read('approved') == read('recovered')
assert read('undone') == read('undo-recover')
assert read('approved')['revision'] < read('undone')['revision']
print(p+': compare, adopt, recover, reverse, recover PASS')
PY
done
