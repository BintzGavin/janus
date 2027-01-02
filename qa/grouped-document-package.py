"""Offline npm and wheel install, ordinary separate-process lifecycle + strict TS."""
import os,pathlib,subprocess,sys,tempfile,zipfile,shutil,tarfile
R=pathlib.Path(__file__).resolve().parents[1]
def run(args,cwd,env=None):
    p=subprocess.run(list(map(str,args)),cwd=cwd,capture_output=True,text=True,timeout=120,
       env={**os.environ,'PIP_NO_INDEX':'1','PIP_DISABLE_PIP_VERSION_CHECK':'1','PIP_NO_CACHE_DIR':'1','npm_config_offline':'true',**(env or {})})
    assert p.returncode==0,(args,p.returncode,p.stdout,p.stderr)
    return p.stdout
with tempfile.TemporaryDirectory() as td:
    d=pathlib.Path(td);pack=d/'pack';pack.mkdir()
    env={'npm_config_cache':str(d/'cache')}
    run(['npm','pack','--offline','--ignore-scripts','--pack-destination',pack],R,env)
    npm,=pack.glob('*.tgz')
    with tarfile.open(npm) as t:
        for n in ('janus_grouped_document.mjs','janus_compose.mjs','janus_compose.d.mts'):
            assert t.extractfile('package/sdk/'+n).read()==(R/'sdk'/n).read_bytes()
    (d/'package.json').write_text('{"name":"grouped-document-consumer","private":true,"type":"module"}')
    run(['npm','install','--offline','--ignore-scripts','--no-audit','--no-fund',npm],d,env)
    src=d/'source';src.mkdir();(src/'sdk').mkdir()
    for n in ('pyproject.toml','README.md','LICENSE','NOTICE','RESIDENT-STDIO.md'):shutil.copyfile(R/n,src/n)
    for p in (R/'sdk').iterdir():
        if p.is_file() and p.suffix in ('.py','.mjs','.json','.mts','.md','.portal'):shutil.copyfile(p,src/'sdk'/p.name)
    run([sys.executable,'-m','pip','wheel','--no-index','--no-deps','--no-build-isolation','--wheel-dir',pack,src],d)
    wheel,=pack.glob('*.whl')
    with zipfile.ZipFile(wheel)as z:
        for n in ('janus_grouped_document.py','janus_grouped_document.mjs'):
            assert z.read('swirlcreative_janus_source/'+n)==(R/'sdk'/n).read_bytes()
    venv=d/'venv';run([sys.executable,'-m','venv','--without-pip',venv],d)
    py=venv/'bin/python';run([sys.executable,'-m','pip','--python',py,'install','--no-index','--no-deps',wheel],d)
    qa=d/'qa';qa.mkdir();fixture=qa/'grouped-document-fixture';shutil.copytree(R/'qa'/fixture.name,fixture)
    # Copy the independent application, use only installed public Compose
    # export and installed Python modules. The low-level local file owner is
    # deliberately loaded from the exact installed source module.
    f=fixture/'client.mjs';s=f.read_text().replace("'../../sdk/janus_compose.mjs'","'@swirlcreative/janus/compose'")
    s=s.replace("'../../sdk/janus_document.mjs'",repr((d/'node_modules/@swirlcreative/janus/sdk/janus_document.mjs').as_uri()));f.write_text(s)
    consumer=qa/'grouped-document.py';shutil.copyfile(R/'qa'/consumer.name,consumer)
    for p in (consumer,fixture/'producer.py'):
        s=p.read_text()
        for n in ('janus_document','janus_grouped_document','janus_executable_store','compose_async_document_client','compose_document_client','janus_storage_handler'):
            s=s.replace('from '+n+' import','from swirlcreative_janus_source.'+n+' import')
        p.write_text(s)
    print(run([py,'-IB',consumer],d).strip())
    tsc=os.environ.get('TSC')
    if tsc:
        typ=d/'types.mts';typ.write_text((R/'qa/grouped-document-types.mts').read_text().replace("'../sdk/janus_compose.mjs'","'@swirlcreative/janus/compose'"))
        run(['node',tsc,'--strict','--noEmit','--module','NodeNext','--moduleResolution','NodeNext','--target','ES2022',typ],d)
        print('Strict installed TypeScript 5.9.3 grouped fields and negative controls PASS')
    print('Exact offline npm/wheel bytes; isolated installed Node/Python grouped document consumer PASS')
