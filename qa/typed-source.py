"""Run the typed Node 24 source client against a real Python-owned SQLite project."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'sdk'))
import janus

def ts(target,op,*args,ok=True):
    r=subprocess.run(['node',str(ROOT/'qa/client.mts'),str(target),op,*map(str,args)],
                     capture_output=True,text=True,timeout=20)
    if not ok:
        assert r.returncode!=0
        return
    assert r.returncode==0,(op,r.stdout,r.stderr)
    return json.loads(r.stdout)

with tempfile.TemporaryDirectory(prefix='janus-typed-') as tmp:
    work=Path(tmp); source=ROOT/'examples/depot';seed=work/'seed.db'
    subprocess.run([sys.executable,'-BS',str(source/'depot.py'),'seed',str(seed)],check=True)
    project=work/'project'
    meta=janus.register(project,source/'spec.json',seed)
    target=work/'target.json'
    descriptor=dict(schema='janus.target/1',owner=meta['owner'],project=str(project))
    target.write_text(json.dumps(descriptor))
    before=ts(target,'state')
    review=ts(target,'review')
    rid=review['id'];winner=review['winner']
    assert winner is not None and isinstance(review['quotes'][winner]['cost'],int)
    assert ts(target,'state')==before
    assert ts(target,'inspect',rid)['before']==before
    # A disposable fixture is explicitly approved here.
    ts(target,'approve',rid,winner,'ts-adopt')
    with janus.client(target) as py:
        adopted=py.recover(rid,'adopt','ts-adopt')
        assert adopted['state']==py.state()!=before
    assert ts(target,'recover',rid,'adopt','ts-adopt')==adopted
    ts(target,'undo',rid,'ts-undo','ts-adopt')
    reversed_receipt=ts(target,'recover',rid,'undo','ts-undo')
    assert reversed_receipt['parent']==adopted['id']
    after=ts(target,'state')
    assert after['revision']>before['revision']
    assert {k:v for k,v in after.items() if k!='revision'}=={k:v for k,v in before.items() if k!='revision'}
    with janus.client(target) as py:
        assert py.recover(rid,'undo','ts-undo')==reversed_receipt
    target.write_text(json.dumps(dict(descriptor,owner='not-the-owner')))
    ts(target,'state',ok=False)
    target.write_text(json.dumps(descriptor))
    assert ts(target,'state')==after
    print('Typed Node client: review, exact adoption receipt, undo, cross-client recovery and owner mismatch PASS')
