#!/usr/bin/env python3
"""Actual C/C++ supervised JSON and SQLite lifecycle; no sockets/network."""
import argparse
import ast
import json
import os
from pathlib import Path
import shutil
import shlex
import sqlite3
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
PY=str(Path(sys.executable).resolve())
LAUNCH=ROOT/'sdk/janus'
RUN=[PY,'-BS',str(ROOT/'sdk/janus_resident_run.py')]

# Share the exact existing C integration's application domain fixtures,
# without executing its module or adding a second provider protocol.
fixture=ast.parse((ROOT/'qa/native-c-resident.py').read_text())
providers={node.targets[0].id:ast.literal_eval(node.value)
           for node in fixture.body if isinstance(node,ast.Assign)
           and len(node.targets)==1 and isinstance(node.targets[0],ast.Name)
           and node.targets[0].id in ('JS','PS')}


def run(args,**kwargs):
    return subprocess.run([str(x) for x in args],capture_output=True,text=True,timeout=45,**kwargs)


def require(p,code=0):
    assert p.returncode==code,(p.args,p.returncode,p.stdout,p.stderr)
    return p


def fields(stderr):
    return dict(part.split('=',1) for part in stderr.strip().split())


parser=argparse.ArgumentParser()
parser.add_argument('--sdk-prefix',type=Path)
args=parser.parse_args()

with tempfile.TemporaryDirectory(prefix='janus-cpp-resident-') as tmp:
    work=Path(tmp)
    c=work/'repair-c';cpp=work/'repair-cpp'
    if args.sdk_prefix is None:
        client=work/'client'
        require(run(['sh',ROOT/'native/build.sh',client]))
        include=client
        common=['-O2','-I'+str(client),'-L'+str(client),'-l:libjanus_local.so.1','-Wl,-rpath,'+str(client)]
        c_source=ROOT/'examples/native-resident/repair.c'
        cpp_source=ROOT/'examples/native-resident/repair.cpp'
    else:
        prefix=args.sdk_prefix.resolve(strict=True)
        include=prefix/'include/janus'
        env=dict(os.environ,PKG_CONFIG_LIBDIR=str(prefix/'lib/pkgconfig'),PKG_CONFIG_PATH='')
        env.pop('PKG_CONFIG_SYSROOT_DIR',None)
        flags=shlex.split(require(run(['pkg-config','--cflags','--libs','janus-local'],env=env)).stdout)
        assert '-ljanus_local' in flags
        common=['-O2',*flags,'-Wl,-rpath,'+str(prefix/'lib')]
        c_source=work/'external.c';cpp_source=work/'external.cpp'
        shutil.copyfile(ROOT/'examples/native-resident/repair.c',c_source)
        shutil.copyfile(ROOT/'examples/native-resident/repair.cpp',cpp_source)
    assert (include/'janus.hpp').read_bytes()==(ROOT/'native/janus.hpp').read_bytes()
    assert (include/'janus.h').read_bytes()==(ROOT/'native/janus.h').read_bytes()
    require(run(['cc','-std=c11',c_source,*common,'-o',c]))
    require(run(['g++','-std=c++17','-Wall','-Wextra','-Werror',cpp_source,*common,'-o',cpp]))
    node=shutil.which('node');assert node
    launch=work/'pinned-launcher.py'
    launch.write_text('#!'+PY+'\nimport os,sys\nos.environ["PATH"]='+
                      repr(str(Path(node).parent)+':/usr/bin:/bin')+
                      '\nos.execv('+repr(str(LAUNCH))+',['+repr(str(LAUNCH))+',*sys.argv[1:]])\n')
    launch.chmod(0o700)

    def register(name,store):
        d=work/name;d.mkdir();project=d/'project'
        if store=='json':
            app=d/'app.mjs';app.write_text(providers['JS'])
            seed=d/'seed.json';seed.write_text(json.dumps(dict(revision=0,free=12,scheduled=0,other='keep')))
        else:
            app=d/'app.py';app.write_text(providers['PS'])
            seed=d/'seed.db'
            with sqlite3.connect(seed) as db:
                db.executescript("CREATE TABLE repairs(tenant TEXT PRIMARY KEY,revision INTEGER,free INTEGER,scheduled INTEGER,previous INTEGER);INSERT INTO repairs VALUES('A',0,12,0,NULL),('B',0,50,0,NULL);CREATE TABLE notes(v TEXT);INSERT INTO notes VALUES('keep');")
        spec=d/'spec.json';spec.write_text(json.dumps(dict(app=app.name,store=store,clock='revision',gate='ok',fields={'hours':[1,100]})))
        owner=json.loads(require(run([launch,'register',project,spec,seed],cwd=d)).stdout)['owner']
        target=d/'target.json';target.write_text(json.dumps(dict(schema='janus.target/1',owner=owner,project=str(project))))
        return d,project,target,owner

    def call(t,o,op,args):
        p=require(run([launch,'stream',t,o],input=json.dumps(dict(op=op,args=args))+'\n'))
        ready,response=p.stdout.splitlines()
        assert json.loads(ready)=={'ready':True}
        return json.loads(response)['result']

    def app(d,t,o,program,*args,launcher=launch):
        p=run([*RUN,launcher,t,o,program,*args],cwd=d)
        assert not p.stdout,(p.args,p.stdout)
        return p

    adopted=dict(revision=1,free=9,scheduled=3)
    reversed_state=dict(revision=2,free=12,scheduled=0)

    def verify(d,project,t,o,store,result,filename):
        rid=result['review']
        a=call(t,o,'recover',[rid,'adopt','adopt-test'])
        u=call(t,o,'recover',[rid,'undo','undo-test'])
        assert a['id']==result['adoption'] and u['id']==result['reversal'] and u['parent']==a['id']
        assert a['state']==adopted and u['state']==reversed_state and call(t,o,'state',[])==reversed_state
        assert (d/filename).read_text().split()==[o,rid,'0','adopt-test','undo-test']
        if store=='sqlite':
            with sqlite3.connect(project/'app.db') as db:
                assert db.execute("SELECT revision,free,scheduled,previous FROM repairs WHERE tenant='B'").fetchone()==(0,50,0,None)
                assert db.execute("SELECT v FROM notes").fetchone()==('keep',)
        else:
            assert json.loads((project/'app.json').read_text())['data']==dict(**reversed_state,other='keep')
        return (a['state'],u['state'])

    for store in ('json','sqlite'):
        d,p,t,o=register(store+'-c',store)
        old=fields(require(app(d,t,o,c)).stderr)
        baseline=verify(d,p,t,o,store,old,'repair-intent')
        d,p,t,o=register(store+'-cpp',store)
        wrong=require(app(d,t,'wrong-original-owner',cpp,'plan'),2)
        assert not (d/'cpp-repair-intent').exists()
        require(app(d,t,o,cpp,'read'))  # Destructor closes an active handle.
        assert call(t,o,'state',[])==dict(revision=0,free=12,scheduled=0)
        plan=fields(require(app(d,t,o,cpp,'plan')).stderr)
        assert call(t,o,'state',[])==adopted
        # A missing receipt closes logical handle; does not replay an approval.
        require(app(d,t,o,cpp,'missing'))
        assert call(t,o,'state',[])==adopted
        result=fields(require(app(d,t,o,cpp,'reverse')).stderr)
        assert plan=={k:result[k] for k in plan}
        assert verify(d,p,t,o,store,result,'cpp-repair-intent')==baseline
        print(store,'actual C / C++ same state and receipt invariants; distinct supervisor recovery PASS',flush=True)

        # One actual provider commit, followed by an intentionally wrong
        # correlated response. The C++ application must stop and recover
        # on a fresh original-owner supervision, not retry.
        d,p,t,o=register(store+'-fault',store)
        requests=d/'requests.jsonl'
        proxy=d/'proxy.py'
        proxy.write_text('#!'+PY+'\n'+f'''import sys,subprocess,json
p=subprocess.Popen([{str(launch)!r},*sys.argv[1:]],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
try:
 print(p.stdout.readline().rstrip('\\n'),flush=True)
 for line in sys.stdin:
  q=json.loads(line);open({str(requests)!r},'a').write(line)
  p.stdin.write(line);p.stdin.flush();r=json.loads(p.stdout.readline())
  if q['op']=='approveKeyed':
   assert r['result']['index']==0;r['result']['index']=1
  print(json.dumps(r,separators=(',',':')),flush=True)
finally:
 p.stdin.close();p.wait(timeout=5)
''')
        proxy.chmod(0o700)
        fault=require(app(d,t,o,cpp,'plan',launcher=proxy),7)
        assert 'unconfirmed' in fault.stderr
        ops=[json.loads(row)['op'] for row in requests.read_text().splitlines()]
        # NUL input, moved-from handles and post-failure calls never reach wire.
        assert ops==['state','review','inspect','resume','approveKeyed'],ops
        assert call(t,o,'state',[])==adopted
        result=fields(require(app(d,t,o,cpp,'reverse')).stderr)
        verify(d,p,t,o,store,result,'cpp-repair-intent')
        print(store,'committed incorrect response refused, one dispatch, separate keyed recovery and reversal PASS',flush=True)
