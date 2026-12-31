"""Qualify the Blood source SDK against two disposable registered applications."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'sdk'))
import janus
P=Path(sys.argv[1]).absolute()
if not P.is_file():raise SystemExit('pass the absolute blood executable')
def command(exe,launcher,target,owner,op,*args,ok=True):
    request=json.dumps(dict(op=op,args=args),separators=(',',':'),ensure_ascii=False)
    result=subprocess.run([exe,launcher,target,owner,request],capture_output=True,text=True,timeout=15)
    if ok:
        assert result.returncode==0,(op,result.stdout,result.stderr)
        return json.loads(result.stdout)
    assert result.returncode!=0,(op,result.stdout)
    return result.stderr
def verify(exe,launcher,folder,domain,seed,metric):
    source=ROOT/'examples'/domain
    choices=json.loads((source/'choices.json').read_text())
    project=folder/'project'; meta=janus.register(project,source/'spec.json',seed)
    owner=meta['owner'];target=folder/'target.json'
    target.write_text(json.dumps(dict(schema='janus.target/1',owner=owner,project=str(project))))
    before=command(exe,launcher,target,owner,'state')
    review=command(exe,launcher,target,owner,'review',choices,metric,'min')
    rid=review['id'];winner=review['winner']
    assert winner is not None and command(exe,launcher,target,owner,'state')==before
    assert command(exe,launcher,target,owner,'inspect',rid)['before']==before
    # Explicit approval of disposable fixture; no automatic retry.
    command(exe,launcher,target,owner,'approveKeyed',rid,winner,'blood-adopt')
    receipt=command(exe,launcher,target,owner,'recover',rid,'adopt','blood-adopt')
    with janus.client(target) as c:
        assert c.recover(rid,'adopt','blood-adopt')==receipt
        assert c.state()==receipt['state']!=before
    command(exe,launcher,target,owner,'undoKeyed',rid,'blood-undo','blood-adopt')
    reverse=command(exe,launcher,target,owner,'recover',rid,'undo','blood-undo')
    assert reverse['parent']==receipt['id']
    end=command(exe,launcher,target,owner,'state')
    clock='edition' if domain=='paint' else 'revision'
    assert end[clock]>before[clock]
    assert {k:v for k,v in end.items() if k!=clock}=={k:v for k,v in before.items() if k!=clock}
    with janus.client(target) as c:assert c.recover(rid,'undo','blood-undo')==reverse
    command(exe,launcher,target,'not-original-owner','state',ok=False)
    command(exe,launcher,target,owner,'approve',rid,winner,ok=False)
    assert command(exe,launcher,target,owner,'state')==end
    # Genuine lost reply: the trusted disposable launcher commits once, then
    # withholds stdout and exits nonzero. No automatic write retry is allowed.
    review2=command(exe,launcher,target,owner,'review',choices,metric,'min')
    lost=folder/'lost-reply'
    lost.write_text('#!/bin/sh\n'+shlex.quote(str(launcher))+' "$@" >/dev/null || exit $?\nexit 91\n')
    lost.chmod(0o700)
    problem=command(exe,lost,target,owner,'approveKeyed',review2['id'],review2['winner'],'lost-adopt',ok=False)
    assert 'unconfirmed' in problem
    recovered=command(exe,launcher,target,owner,'recover',review2['id'],'adopt','lost-adopt')
    with janus.client(target) as c:
        assert c.recover(review2['id'],'adopt','lost-adopt')==recovered
        assert c.state()==recovered['state']
    assert recovered['state'][clock]==end[clock]+1
    command(exe,launcher,target,owner,'undoKeyed',review2['id'],'lost-undo','lost-adopt')
    print(domain+': native Blood review/adopt/recover/undo, Python recovery, owner/key controls and lost-reply recovery PASS')
with tempfile.TemporaryDirectory(prefix='janus-blood-') as temp:
    work=Path(temp)
    # Build the native example from the source package.
    exe=work/'client'
    subprocess.run([P,'check'],cwd=ROOT/'sdk/blood/example',check=True)
    subprocess.run([P,'build','-o',exe],cwd=ROOT/'sdk/blood/example',check=True)
    # The Blood client's documented process environment has a minimal PATH. Select the
    # existing Node executable explicitly for this trusted test wrapper.
    node=shutil.which('node')
    if not node:raise SystemExit('Node 24 is required for the JSON fixture')
    launcher=work/'launcher'
    launcher.write_text('#!/bin/sh\nPATH='+shlex.quote(str(Path(node).resolve().parent)+':/usr/bin:/bin')+'\nexport PATH\nexec '+shlex.quote(str(ROOT/'sdk/janus'))+' "$@"\n')
    launcher.chmod(0o700)
    # A trusted fixture launcher that produces bad replies or no reply.
    for name,body in [
        ('extra','printf %s '+shlex.quote('{"ready":true}\n{"result":1,"error":"oops"}\n')),
        ('suffix','printf %s '+shlex.quote('{"ready":true}\n{"result":1}2\n')),
        ('invalid','printf %s '+shlex.quote('{"ready":true}\nnot-json\n')),
        ('timeout','sleep 20')]:
        bad=work/name
        bad.write_text('#!/bin/sh\n'+body+'\n')
        bad.chmod(0o700)
        start=time.monotonic()
        err=command(exe,bad,work/'target.json','owner','state',ok=False)
        assert 'unconfirmed' in err,(name,err)
        assert time.monotonic()-start<9,(name,'deadline failed')
    print('malformed/ambiguous replies and five-second deadline PASS')
    for domain,metric in [('depot','cost'),('paint','grams')]:
        folder=work/domain;folder.mkdir()
        seed=ROOT/'examples'/domain/'seed.json'
        if domain=='depot':
            seed=folder/'seed.db'
            subprocess.run([sys.executable,'-BS',ROOT/'examples/depot/depot.py','seed',seed],check=True)
            verify(exe,ROOT/'sdk/janus',folder,domain,seed,metric)
        else:verify(exe,launcher,folder,domain,seed,metric)
