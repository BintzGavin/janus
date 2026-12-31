"""Single enumerator shared by the private inventory and deterministic distributor."""
from pathlib import Path
import sys,hashlib,json,zipfile
VERSION='0.2.0-rc.14'
PACKAGE='janus-'+VERSION+'.pyz'
ARCHIVE='Janus-Linux-RC14.zip'
RECORD='Janus-Linux-RC14.release.json'
ROOT='JanusLocal/'
FROZEN=['README.md','REPORT.md','CLIENTS.md','OPERATIONS.md','PROVENANCE.md','SIGNING.md',
 'REPRODUCE.md','SOURCE_REVISION','provenance.json',PACKAGE,
 'tools/build.py','tools/install.py','tools/distribute.py','tools/inventory.py','tools/verify.py',
 'tools/prior.json','tools/clients.json','qa/compose.py','COMPOSE.md','evidence14/compose.json',
 'examples/peer/demo_id.mjs','examples/peer/test_certs.py','examples/peer/pickup.mjs','examples/peer/demo.mjs','tools/peer.json','PEER.md','tools/keys.json','KEYS.md','examples/keys/shipping.mjs','examples/keys/apps.mjs','BRIDGE.md','DOCS-DELTA.md',
 *['native/'+n for n in ('client.cpp','api.map','value.hpp','wire.c','wire.h','__init__.py','wheel.py')],
 *['examples/bridge/'+n for n in ('intent.c','pantry.py','guided.py','history.c','history.py')],'examples/files/route.py',
 *['pipe/'+name for name in ('build.py','native-spec.json','portal.json','native/wire.c','native/wire.h','src/main.portal','src/protocol.portal')],
 'qa/ipc_utils.py','qa/ipc_host.py','qa/targets.py','qa/client.mts','qa/via.mjs','qa/billing/bills.json',
 'examples/service/owner.py','examples/service/paint.mjs','examples/service/review.mjs',
 'examples/depot/depot.py','examples/depot/app.py','examples/depot/spec.json','examples/depot/choices.json',
 *['examples/files/'+name for name in ('app.json','choices.json','correct.mjs','demo.py','compare.py','depot.json','guides.mjs','seed.json')],
 *['examples/paint/'+name for name in ('app.mjs','choices.json','seed.json','spec.json')]]
def encode(x):return (json.dumps(x,sort_keys=True,indent=2)+'\n').encode()
def pin(b):return dict(bytes=len(b),sha256=hashlib.sha256(b).hexdigest())
def need(cond,msg):
    if not cond:raise ValueError(msg)
def members():
    with zipfile.ZipFile(PACKAGE)as z:
        m=json.loads(z.read('release.json'))
        need(m['version']==VERSION and m['sourceRevision']==Path('SOURCE_REVISION').read_text().strip(),'incorrect version')
        sdk=['sdk/'+n for n in m['files']]
        need(sorted(sdk)==sorted(str(p)for p in Path('sdk').iterdir()if p.is_file()),'unexpected SDK file')
        sdk.extend(m['clients']);sdk.extend(m['keys']);sdk.extend(m['peer'])
        for n,pinval in {**m['clients'],**m['keys'],**m['peer']}.items():
            need(z.read(n)==Path(n).read_bytes() and pin(z.read(n))['sha256']==pinval,'client payload differs')
        need(sorted(z.namelist())==sorted([*m['files'],*m['clients'],*m['keys'],*m['peer'],'release.json','__main__.py']),'unexpected installer content')
        for name,h in m['files'].items():
            need(z.read(name)==Path('sdk',name).read_bytes()and pin(z.read(name))['sha256']==h,'changed SDK file '+name)
        need(z.read('__main__.py')==Path('tools/install.py').read_bytes(),'installer differs')
        need(json.loads(Path('tools/prior.json').read_bytes())==m['priorManifests'],'release pins differ')
        inside={name:pin(z.read(name))for name in z.namelist()}
    entries={n:Path(n).read_bytes()for n in sorted([*FROZEN,*sdk])}
    provenance=json.loads(entries['provenance.json'])
    for name,data in entries.items():
        if name in provenance['files']:need(pin(data)['sha256']==provenance['files'][name]['sha256'],'provenance differs '+name)
    need(provenance['sdkRevision']==m['sourceRevision'],'source pin mismatch')
    manifest=dict(format='janus.inventory/2',version=VERSION,sourceRevision=m['sourceRevision'],
        files={n:pin(data)for n,data in entries.items()},insideInstaller=inside,
        excludes=['MANIFEST.json','SHA256SUMS'],hostAndOrigins='provenance.json',issuer=None,licenseDecision=None)
    return entries,encode(manifest)
if __name__=='__main__':
    _,b=members()
    with open(sys.argv[1],'xb')as f:f.write(b)
