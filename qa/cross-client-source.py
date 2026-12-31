#!/usr/bin/env python3
"""Source checkout qualification: registered JSON/SQLite with two client languages."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sdk"))
import janus

def call_node(target, op, *args):
    # Dynamic import of a trusted SDK path; commands are closed over below.
    program = """
const {client}=await import(process.argv[1]);
const [target,op,raw]=process.argv.slice(2);
const c=await client(target);
try{
  const methods={state:()=>c.state(),history:()=>c.history(),
    inspect:id=>c.inspect(id),approve:(id,i,k)=>c.approveKeyed(id,i,k),
    recover:(id,op,k)=>c.recover(id,op,k),undo:(id,k,p)=>c.undoKeyed(id,k,p)};
  console.log(JSON.stringify(await methods[op](...JSON.parse(raw))));
}finally{await c.close();}
"""
    raw = subprocess.check_output(
        ["node", "--input-type=module", "-e", program, (ROOT / "sdk/janus.mjs").as_uri(),
         str(target), op, json.dumps(args)], timeout=20)
    return json.loads(raw)

def run(work, domain, metric, choices, seed):
    project = work / "project"
    meta = janus.register(project, ROOT / "examples" / domain / "spec.json", seed)
    target = work / "target.json"
    target.write_text(json.dumps(dict(schema="janus.target/1", owner=meta["owner"], project=str(project))))
    with janus.client(target) as c:
        before = c.state()
        review = c.review(choices, metric, "min")
        rid, winner = review["id"], review["winner"]
        assert winner is not None and c.state() == before
    assert call_node(target, "state") == before
    details = call_node(target, "inspect", rid)
    assert details["before"] == before and details["quotes"] == review["quotes"]
    # This is an explicitly approved mutation of a disposable fixture only.
    adopted = call_node(target, "approve", rid, winner, "fixture-approve")
    with janus.client(target) as c:
        receipt = c.recover(rid, "adopt", "fixture-approve")
        after = c.state()
        assert receipt["state"] == after and after != before
        assert c.inspect(rid)["adopt"] == receipt
        c.undo_keyed(rid, "fixture-undo", "fixture-approve")
        reversed_receipt = c.recover(rid, "undo", "fixture-undo")
        final = c.state()
        assert reversed_receipt["parent"] == receipt["id"]
    assert call_node(target, "recover", rid, "adopt", "fixture-approve") == receipt
    assert call_node(target, "recover", rid, "undo", "fixture-undo") == reversed_receipt
    assert call_node(target, "state") == final
    clock = "edition" if domain == "paint" else "revision"
    assert final[clock] > after[clock] > before[clock]
    # The app's view, excluding its monotonically advancing revision, returns to its original value.
    assert {k:v for k,v in final.items() if k != clock} == {k:v for k,v in before.items() if k != clock}
    print(f"{domain}: Python review → Node adopt → Python recover/undo → Node recover PASS")

def main():
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        for domain, metric in (("paint", "grams"), ("depot", "cost")):
            work = root / domain
            work.mkdir(mode=0o700)
            source = ROOT / "examples" / domain
            choices = json.loads((source / "choices.json").read_text())
            seed = source / "seed.json"
            if domain == "depot":
                seed = work / "start.db"
                subprocess.run([sys.executable, "-BS", str(source / "depot.py"), "seed", str(seed)], check=True)
            run(work, domain, metric, choices, seed)
if __name__ == "__main__":
    main()
