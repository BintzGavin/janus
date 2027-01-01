"""Actual offline npm and Python source packages preserve the internal Compose snapshot."""
import os,pathlib,subprocess,sys,tarfile,tempfile,zipfile,shutil
R=pathlib.Path(__file__).resolve().parents[1]
MODULES=('janus.mjs','janus_compose.mjs','compose_document.mjs','compose_async.mjs','compose_snapshot.mjs','compose_engine.mjs')
def run(args,cwd,env=None):
    r=subprocess.run(list(map(str,args)),cwd=cwd,capture_output=True,text=True,timeout=120,
      env={**os.environ,'PIP_NO_INDEX':'1','PIP_DISABLE_PIP_VERSION_CHECK':'1','PIP_NO_CACHE_DIR':'1',**(env or {})})
    assert r.returncode==0,(args,r.stdout,r.stderr);return r.stdout
def exercise(directory,entry):
    path=directory/'snapshot.mjs';shutil.copyfile(R/'qa/compose-snapshot.mjs',path)
    result=run(['node',path,entry],directory)
    assert 'keyed recovery PASS'in result,result
    return result.strip()
with tempfile.TemporaryDirectory()as td:
    d=pathlib.Path(td);pack=d/'pack';pack.mkdir();consumer=d/'consumer';consumer.mkdir()
    env={'npm_config_cache':str(d/'cache'),'npm_config_offline':'true'}
    run(['npm','pack','--offline','--ignore-scripts','--pack-destination',pack],R,env)
    npm,=pack.glob('*.tgz')
    with tarfile.open(npm)as t:
        for name in MODULES:assert t.extractfile('package/sdk/'+name).read()==(R/'sdk'/name).read_bytes(),name
    (consumer/'package.json').write_text('{"name":"snapshot-consumer","private":true,"type":"module"}')
    run(['npm','install','--offline','--ignore-scripts','--no-audit','--no-fund',npm],consumer,env)
    print('Installed npm:',exercise(consumer,'@swirlcreative/janus/compose'))
    src=d/'source';src.mkdir();(src/'sdk').mkdir()
    for name in ('pyproject.toml','README.md','LICENSE','NOTICE','RESIDENT-STDIO.md'):shutil.copyfile(R/name,src/name)
    for p in (R/'sdk').iterdir():
        if p.is_file() and p.suffix in ('.py','.mjs','.json','.mts','.md','.portal'):shutil.copyfile(p,src/'sdk'/p.name)
    run([sys.executable,'-m','pip','wheel','--no-index','--no-deps','--no-build-isolation','--wheel-dir',pack,src],d)
    wheel,=pack.glob('*.whl')
    with zipfile.ZipFile(wheel)as z:
        for name in MODULES:assert z.read('swirlcreative_janus_source/'+name)==(R/'sdk'/name).read_bytes(),name
    venv=d/'venv';run([sys.executable,'-m','venv','--without-pip',venv],d)
    py=venv/'bin/python';run([sys.executable,'-m','pip','--python',py,'install','--no-index','--no-deps',wheel],d)
    actual=run([py,'-IB','-c','from swirlcreative_janus_source import janus;import pathlib;print(pathlib.Path(janus.__file__).with_name("janus_compose.mjs").as_uri())'],d).strip()
    assert str(venv)in actual
    print('Installed wheel:',exercise(d,actual))
