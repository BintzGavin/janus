"""Actual offline npm and Python wheel source consumption by native Portal."""
import argparse,os,pathlib,subprocess,sys,tempfile,tarfile,zipfile,shutil
R=pathlib.Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser();p.add_argument('--portal',required=True,type=pathlib.Path);a=p.parse_args();P=a.portal.resolve()
def run(args,cwd,env=None):
    p=subprocess.run(list(map(str,args)),cwd=cwd,capture_output=True,text=True,timeout=180,
                     env={**os.environ,'PIP_NO_INDEX':'1','PIP_DISABLE_PIP_VERSION_CHECK':'1','PIP_NO_CACHE_DIR':'1',**(env or {})})
    assert p.returncode==0,(args,p.returncode,p.stdout,p.stderr)
    return p.stdout
def exercise(d,sdk,launcher,import_path):
    d.mkdir()
    for name in ('library.mjs','workshop.mjs'):
        f=d/name
        f.write_text((R/'qa'/name).read_text().replace("'../sdk/janus_compose.mjs'",repr(import_path)))
    return run([sys.executable,'-BS',R/'qa/native-compose-decision.py','--portal',P],d,{
        'JANUS_DECISION_SDK':str(sdk),'JANUS_DECISION_LAUNCHER':str(launcher),
        'JANUS_DECISION_APP':str(d/'library.mjs'),'JANUS_DECISION_HTTP_FIXTURE':str(d/'workshop.mjs')})
with tempfile.TemporaryDirectory()as td:
    d=pathlib.Path(td);pack=d/'pack';pack.mkdir();consumer=d/'consumer';consumer.mkdir()
    npm_env={'npm_config_cache':str(d/'cache'),'npm_config_offline':'true'}
    run(['npm','pack','--offline','--ignore-scripts','--pack-destination',pack],R,npm_env)
    npm,=pack.glob('*.tgz')
    with tarfile.open(npm)as t:
        for n in ('janus_compose_decision.portal','janus_compose_decision_cli.py','janus'):
            assert t.extractfile('package/sdk/'+n).read()==(R/'sdk'/n).read_bytes()
    (consumer/'package.json').write_text('{"name":"native-decision-consumer","private":true,"type":"module"}')
    run(['npm','install','--offline','--ignore-scripts','--no-audit','--no-fund',npm],consumer,npm_env)
    sdk=consumer/'node_modules/@swirlcreative/janus/sdk'
    print('Offline npm source:',exercise(consumer/'native',sdk,sdk/'janus','@swirlcreative/janus/compose').strip())
    src=d/'source';src.mkdir();(src/'sdk').mkdir()
    for n in ('pyproject.toml','README.md','LICENSE','NOTICE','RESIDENT-STDIO.md'):shutil.copyfile(R/n,src/n)
    for f in (R/'sdk').iterdir():
        if f.is_file()and f.suffix in ('.py','.mjs','.json','.mts','.md','.portal'):shutil.copyfile(f,src/'sdk'/f.name)
    run([sys.executable,'-m','pip','wheel','--no-index','--no-deps','--no-build-isolation','--wheel-dir',pack,src],d)
    wheel,=pack.glob('*.whl')
    with zipfile.ZipFile(wheel)as z:
        for n in ('janus_compose_decision.portal','janus_compose_decision_cli.py'):
            assert z.read('swirlcreative_janus_source/'+n)==(R/'sdk'/n).read_bytes()
    venv=d/'venv';run([sys.executable,'-m','venv','--without-pip',venv],d)
    py=venv/'bin/python';run([sys.executable,'-m','pip','--python',py,'install','--no-index','--no-deps',wheel],d)
    sdk=pathlib.Path(run([py,'-IB','-c','from swirlcreative_janus_source import janus;import pathlib;print(pathlib.Path(janus.__file__).parent)'],d).strip())
    launcher=d/'wheel-launcher'
    launcher.write_text('#!/bin/sh\n[ "$1" = compose-decision ] || exit 2\nshift\nexec "'+str(py)+'" -IB -m swirlcreative_janus_source.janus_compose_decision_cli "$@"\n');launcher.chmod(0o700)
    print('Offline wheel source:',exercise(d/'wheel-native',sdk,launcher,(sdk/'janus_compose.mjs').as_uri()).strip())
