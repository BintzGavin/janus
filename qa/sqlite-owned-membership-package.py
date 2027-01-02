"""Build offline source packages and run actual package-to-package owned membership."""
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
        for n in ('janus_sqlite_table_projection.mjs','janus_compose.d.mts'):
            assert t.extractfile('package/sdk/'+n).read()==(R/'sdk'/n).read_bytes()
    (d/'package.json').write_text('{"name":"owned-membership-consumer","private":true,"type":"module"}')
    run(['npm','install','--offline','--ignore-scripts','--no-audit','--no-fund',npm],d,env)
    src=d/'source';src.mkdir();(src/'sdk').mkdir()
    for n in ('pyproject.toml','README.md','LICENSE','NOTICE','RESIDENT-STDIO.md'):shutil.copyfile(R/n,src/n)
    for p in (R/'sdk').iterdir():
        if p.is_file() and p.suffix in ('.py','.mjs','.json','.mts','.md','.portal'):shutil.copyfile(p,src/'sdk'/p.name)
    run([sys.executable,'-m','pip','wheel','--no-index','--no-deps','--no-build-isolation','--wheel-dir',pack,src],d)
    wheel,=pack.glob('*.whl')
    with zipfile.ZipFile(wheel)as z:
        for n in ('janus_sqlite_table_projection.py','janus_sqlite_table_projection.mjs'):
            assert z.read('swirlcreative_janus_source/'+n)==(R/'sdk'/n).read_bytes()
    venv=d/'venv';run([sys.executable,'-m','venv','--without-pip',venv],d)
    py=venv/'bin/python';run([sys.executable,'-m','pip','--python',py,'install','--no-index','--no-deps',wheel],d)
    fixture=d/'sqlite-owned-membership.mjs'
    fixture.write_text((R/'qa'/fixture.name).read_text().replace("'../sdk/janus_compose.mjs'","'@swirlcreative/janus/compose'"))
    consumer=d/'sqlite-owned-membership.py';shutil.copyfile(R/'qa'/consumer.name,consumer)
    print(run([py,'-IB',consumer],d,{'JANUS_INSTALLED_OWNED_MEMBERSHIP':'1','JANUS_OWNED_MEMBERSHIP_NODE_FIXTURE':str(fixture)}).strip())
    print('Exact offline npm/wheel source bytes, isolated installed Node/Python owned-membership consumer PASS')

    fixture=d/'sqlite-grouped-projection.mjs'
    fixture.write_text((R/'qa'/fixture.name).read_text().replace("'../sdk/janus_compose.mjs'","'@swirlcreative/janus/compose'"))
    consumer=d/'sqlite-grouped-projection.py';shutil.copyfile(R/'qa'/consumer.name,consumer)
    print(run([py,'-IB',consumer],d,{'JANUS_INSTALLED_GROUPS':'1','JANUS_GROUPS_NODE_FIXTURE':str(fixture)}).strip())
    tsc=os.environ.get('TSC')
    if tsc:
        shutil.copyfile(R/'qa/sqlite-table-projection-types.mts',d/'types.mts')
        run(['node',tsc,'--strict','--noEmit','--module','NodeNext','--moduleResolution','NodeNext','--target','ES2022','types.mts'],d)
        print('Strict installed TypeScript fixed, owned and grouped projection controls PASS')
