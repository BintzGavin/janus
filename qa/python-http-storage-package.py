"""Offline wheel and separate installed Python consumer with Node app fixture."""
import os,pathlib,subprocess,sys,tempfile,zipfile,shutil
R=pathlib.Path(__file__).resolve().parents[1]
def run(args,cwd,env=None):
    p=subprocess.run(list(map(str,args)),cwd=cwd,capture_output=True,text=True,timeout=120,
                     env={**os.environ,'PIP_NO_INDEX':'1','PIP_DISABLE_PIP_VERSION_CHECK':'1','PIP_NO_CACHE_DIR':'1',**(env or {})})
    assert p.returncode==0,(args,p.returncode,p.stdout,p.stderr)
    return p.stdout
with tempfile.TemporaryDirectory() as td:
    d=pathlib.Path(td);src=d/'source';src.mkdir();(src/'sdk').mkdir();pack=d/'pack';pack.mkdir()
    for n in ('pyproject.toml','README.md','LICENSE','NOTICE','RESIDENT-STDIO.md'):shutil.copyfile(R/n,src/n)
    for p in (R/'sdk').iterdir():
        if p.is_file() and p.suffix in ('.py','.mjs','.json','.mts','.md','.portal'):shutil.copyfile(p,src/'sdk'/p.name)
    run([sys.executable,'-m','pip','wheel','--no-index','--no-deps','--no-build-isolation','--wheel-dir',pack,src],d)
    wheel,=pack.glob('*.whl')
    with zipfile.ZipFile(wheel)as z:
        for name in ('janus_http_store.py','janus_executable_store.py'):
            assert z.read('swirlcreative_janus_source/'+name)==(R/'sdk'/name).read_bytes()
    venv=d/'venv';run([sys.executable,'-m','venv','--without-pip',venv],d)
    py=venv/'bin/python';run([sys.executable,'-m','pip','--python',py,'install','--no-index','--no-deps',wheel],d)
    uri=run([py,'-IB','-c','from swirlcreative_janus_source import janus;import pathlib;print(pathlib.Path(janus.__file__).with_name("janus_compose.mjs").as_uri())'],d).strip()
    assert str(venv) in uri
    fixture=d/'workshop.mjs';fixture.write_text((R/'qa'/fixture.name).read_text().replace("'../sdk/janus_compose.mjs'",repr(uri)))
    oracle=d/'oracle.json';shutil.copyfile(R/'qa'/oracle.name,oracle)
    consumer=d/'python-http-storage.py';shutil.copyfile(R/'qa'/consumer.name,consumer)
    print(run([py,'-IB',consumer],d,{'JANUS_INSTALLED_HTTP':'1','JANUS_HTTP_FIXTURE':str(fixture),'JANUS_HTTP_ORACLE':str(oracle)}).strip())
    print('Exact offline source wheel and isolated installed HTTP app consumer PASS')
