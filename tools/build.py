import hashlib,json,zipfile,re,sys
from pathlib import Path
files={s.name:s.read_bytes()for s in Path('sdk').iterdir()if s.is_file()}
v=re.search("version='([^']+)'",files['janus.mjs'].decode())[1]
assert v.encode()in files['janus.py']
if hashlib.sha256(files['januspipe']).hexdigest()!='5393aa7814b1937b6fa432fa41f39ba31abd21fd8f184e3ca8ed1957a7086110':
    raise SystemExit('expected the pinned Janus Pipe build')
m=dict(version=v,protocol='janus.local/1',files={k:hashlib.sha256(b).hexdigest()for k,b in files.items()},
       **{'from':'0.2.0-rc.13'})
extra={'clients/'+p.name:p.read_bytes() for p in Path('clients').iterdir() if p.is_file()}
pins=json.loads(Path('tools/clients.json').read_bytes())
if {n:hashlib.sha256(b).hexdigest() for n,b in extra.items()}!=pins:raise ValueError('wrong client payload')
m['clients']=pins
files.update(extra)
pack={'keys/'+p.name:p.read_bytes() for p in Path('keys').iterdir() if p.is_file()}
m['keys']=json.loads(Path('tools/keys.json').read_bytes())
if {n:hashlib.sha256(b).hexdigest() for n,b in pack.items()}!=m['keys']:raise ValueError('wrong Keys payload')
files.update(pack)
peer=Path('peer/loop.mjs').read_bytes()
m['peer']=json.loads(Path('tools/peer.json').read_text())
if m['peer']!={'peer/loop.mjs':hashlib.sha256(peer).hexdigest()}:raise ValueError('wrong Peer payload')
files['peer/loop.mjs']=peer
m['sourceRevision']=Path('SOURCE_REVISION').read_text().strip()
assert re.fullmatch('[0-9a-f]{40}',m['sourceRevision'])
m['priorManifests']=json.loads(Path('tools/prior.json').read_bytes())
files['release.json']=json.dumps(m,sort_keys=True).encode()
files['__main__.py']=Path('tools/install.py').read_bytes()
out=Path(sys.argv[1] if len(sys.argv)>1 else 'janus-'+v+'.pyz')
with zipfile.ZipFile(out,'x')as z:
    for k in sorted(files):
        info=zipfile.ZipInfo(k,(2026,1,1,0,0,0))
        info.external_attr=0o100600<<16
        z.writestr(info,files[k],compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
print(v,out.stat().st_size,hashlib.sha256(out.read_bytes()).hexdigest())
