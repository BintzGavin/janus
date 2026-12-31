"""Test support for genuine installed services, old releases and local projects."""
from ipc_utils import *
from pathlib import Path
jsc=[*node,'qa/via.mjs']
files=root/'examples/files'
choices=read(files/'choices.json')
def cli(kit,*args):
    return json.loads(sp.check_output([kit/'janus',*map(str,args)],timeout=15))
def js(kit,target,*args):
    return json.loads(sp.check_output([*jsc,kit,target,*map(str,args)],timeout=15))
def reject(fn):
    try:fn()
    except Exception as ex:return str(ex)
    raise AssertionError('unexpected acceptance')
def prepare(tmp,domain,n=0):
    tmp.mkdir(mode=0o700,exist_ok=True)
    spec=tmp/'app.json'
    if domain=='file':
        shutil.copy(files/'app.json',spec)
        shutil.copy(files/'guides.mjs',tmp/'guides.mjs')
        data=read(files/'seed.json')
        # Perturb input order and existing unsent work independently of each policy.
        shift=n%len(data['files'])
        data['files']=data['files'][shift:]+data['files'][:shift]
        data['queue']+=[dict(batch='base'+str(i),files=['map'+str(i)])for i in range(n)]
        (tmp/'guides.json').write_text(json.dumps(data))
    elif domain=='db':
        shutil.copy(files/'depot.json',spec)
        shutil.copy('examples/depot/app.py',tmp/'app.py')
        depot.seed(tmp/'fleet.db')
    return spec
def enable(kit,spec,direct=False):
    target=spec.parent/'target.json'
    if direct=='js':d=json.loads(sp.check_output([*node,kit/'janus_sidecar.mjs','app-enable',spec]))
    elif direct:d=json.loads(sp.check_output([*node,'qa/file_direct.mjs','app-enable',spec]))
    else:d=cli(kit,'app-enable',spec)
    assert d['schema']=='janus.target/1'and not Path(d['socket']).exists()
    target.write_text(json.dumps(d))
    return target
@contextmanager
def side(kit,target,direct=False):
    d=read(target)
    args=['app-serve',target.parent/'app.json',d['owner']]
    cmd=[*node,kit/'janus_sidecar.mjs']if direct=='js'else [*node,'qa/file_direct.mjs']if direct else [kit/'janus']
    p=sp.Popen([*cmd,*args],stdout=sp.PIPE,text=True)
    try:
        assert fetch(p)==d
        yield p
    finally:
        if p.poll() is None:p.terminate()
        try:rc=p.wait(timeout=5)
        except sp.TimeoutExpired:p.kill();p.wait();raise
        p.stdout.close()
        assert rc==0,rc
def file_change(file,capacity=9):
    sp.check_call([*node,files/'correct.mjs',file,str(capacity)])
@contextmanager
def subject(kit,tmp,domain):
    target=tmp/'target.json'
    if domain in ('file','db'):
        target=enable(kit,prepare(tmp,domain))
        with side(kit,target):
            if domain=='db':depot.service(tmp/'fleet.db')
            yield target
    elif domain=='memory':
        with launch(kit,None,tmp/'live.sock',engine='memory')as p:
            target.write_text(json.dumps(dict(schema='janus.target/1',owner=p.owner,socket=str(p.path))))
            yield target
    else:
        if domain=='project':
            depot.seed(tmp/'start.db')
            depot.service(tmp/'start.db')
            meta=cli(kit,'register',tmp/'project','examples/depot/spec.json',tmp/'start.db')
        else:meta=cli(kit,'register',tmp/'project','examples/paint/spec.json','examples/paint/seed.json')
        target.write_text(json.dumps(dict(schema='janus.target/1',owner=meta['owner'],project=str(tmp/'project'))))
        yield target
def options(domain):
    if domain=='file':return choices,'score','max'
    if domain in ('project','db'):return cases['depot']
    return read('examples/paint/choices.json'),'grams','min'
