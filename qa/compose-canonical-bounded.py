"""Canonical bytes, rejection behavior, and bounded-copy fallback."""
import json,pathlib,random,subprocess,sys
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'sdk'))
import compose_document_client as client

def reject(value):
    checks=[]
    for encode in (client._canonical_legacy,client.canonical):
        try: encode(value)
        except (ValueError,UnicodeError) as error: checks.append((type(error),str(error)))
    assert len(checks)==2 and checks[0]==checks[1]

rng=random.Random(3071)
leaves=[None,False,True,0,-9007199254740991,9007199254740991,'é','冬','𝄞','\x00\n\t\r"\\','\u2028\u2029']
keys=['a','z','01','10','2',' ','!','"','\\','~']
def make(depth):
    if not depth or rng.randrange(3)==0:return rng.choice(leaves)
    if rng.randrange(2)==0:return [make(depth-1)for _ in range(rng.randrange(5))]
    return {k:make(depth-1)for k in rng.sample(keys,rng.randrange(5))}
valid=leaves+[make(5)for _ in range(512)]
js="import{canonical}from './sdk/compose_engine.mjs';import fs from 'node:fs';console.log(JSON.stringify(JSON.parse(fs.readFileSync(0,'utf8')).map(canonical)))"
out=subprocess.run(['node','--input-type=module','-e',js],cwd=ROOT,input=json.dumps(valid,ensure_ascii=False),text=True,capture_output=True,check=True)
assert [client.canonical(v)for v in valid]==json.loads(out.stdout)
assert all(client.canonical(v)==client._canonical_legacy(v)for v in valid)

def depth(n):
    v=None
    for _ in range(n):v=[v]
    return v
assert client.canonical(depth(48))==client._canonical_legacy(depth(48))
cycle=[];cycle.append(cycle)
for value in [9007199254740992,1.,float('nan'),{'é':0},{'':0},'\ud800',depth(49),cycle,[None]*32768+['\ud800']]:
    reject(value)
for size,wants_fallback in [(32767,False),(32768,True)]:
    legacy=client._canonical_legacy;calls=[]
    def tracked(value,depth=0):
        calls.append(True);client._canonical_legacy=legacy
        return legacy(value,depth)
    try:
        client._canonical_legacy=tracked
        value=[0]*size
        assert client.canonical(value)==json.dumps(value,separators=(',',':'))
        assert bool(calls)==wants_fallback
    finally:client._canonical_legacy=legacy
large=[{'a':1,'b':2}for _ in range(320000)]
assert client.canonical(large)==client._canonical_legacy(large)
print('Canonical Node parity, exact rejections, copy budget boundary, dense large fallback PASS')
