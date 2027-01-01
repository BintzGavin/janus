"""Build two offline source packages and run the native normalized SQLite test outside the checkout."""
import os,pathlib,subprocess,sys,tarfile,tempfile,zipfile,shutil
R=pathlib.Path(__file__).resolve().parents[1]
def run(args,cwd,env=None):
    result=subprocess.run(list(map(str,args)),cwd=cwd,capture_output=True,text=True,timeout=120,
                          env={**os.environ,'PIP_NO_INDEX':'1','PIP_DISABLE_PIP_VERSION_CHECK':'1','PIP_NO_CACHE_DIR':'1',**(env or {})})
    assert result.returncode==0,(args,result.returncode,result.stdout,result.stderr)
    return result.stdout
def exercise(path,import_path):
    original=(R/'qa/sqlite-table-projection.mjs').read_text()
    assert original.count("'../sdk/janus_compose.mjs'")==1
    path.write_text(original.replace("'../sdk/janus_compose.mjs'",repr(import_path)).replace("new URL('../sdk/janus_sqlite_table_projection.mjs',import.meta.url)",repr(str(path.parent/'node_modules/@swirlcreative/janus/sdk/janus_sqlite_table_projection.mjs') if import_path.startswith('@') else import_path.replace('file://','').replace('janus_compose.mjs','janus_sqlite_table_projection.mjs'))))
    out=run(['node',path],path.parent)
    assert 'trigger rollback / recovery and undo PASS' in out and 'affinity guards PASS' in out,out
    return out.strip()
with tempfile.TemporaryDirectory() as td:
    d=pathlib.Path(td);pack=d/'pack';pack.mkdir();consumer=d/'consumer';consumer.mkdir()
    env={'npm_config_cache':str(d/'cache'),'npm_config_offline':'true'}
    run(['npm','pack','--offline','--ignore-scripts','--pack-destination',pack],R,env)
    npm,=pack.glob('*.tgz')
    with tarfile.open(npm) as t:
        assert t.extractfile('package/sdk/janus_sqlite_table_projection.mjs').read()==(R/'sdk/janus_sqlite_table_projection.mjs').read_bytes()
    (consumer/'package.json').write_text('{"name":"projection-consumer","private":true,"type":"module"}')
    run(['npm','install','--offline','--ignore-scripts','--no-audit','--no-fund',npm],consumer,env)
    print('Installed npm:',exercise(consumer/'projection.mjs','@swirlcreative/janus/compose'))
    shutil.copy(R/'qa/sqlite-table-projection-types.mts',consumer/'types.mts')
    tsc=os.environ['TSC'];print(run(['node',tsc,'--strict','--noEmit','--module','NodeNext','--moduleResolution','NodeNext','--target','ES2022','types.mts'],consumer,env));print('Strict TypeScript inferred state and expected-error controls PASS')
    src=d/'source';src.mkdir();(src/'sdk').mkdir()
    for name in ('pyproject.toml','README.md','LICENSE','NOTICE','RESIDENT-STDIO.md'):shutil.copyfile(R/name,src/name)
    for p in (R/'sdk').iterdir():
        if p.is_file() and p.suffix in ('.py','.mjs','.json','.mts','.md','.portal'):shutil.copyfile(p,src/'sdk'/p.name)
    run([sys.executable,'-m','pip','wheel','--no-index','--no-deps','--no-build-isolation','--wheel-dir',pack,src],d)
    wheel,=pack.glob('*.whl')
    with zipfile.ZipFile(wheel) as z:
        assert z.read('swirlcreative_janus_source/janus_sqlite_table_projection.mjs')==(R/'sdk/janus_sqlite_table_projection.mjs').read_bytes()
    venv=d/'venv';run([sys.executable,'-m','venv','--without-pip',venv],d)
    py=venv/'bin/python';run([sys.executable,'-m','pip','--python',py,'install','--no-index','--no-deps',wheel],d)
    actual=run([py,'-IB','-c','from swirlcreative_janus_source import janus;import pathlib;print(pathlib.Path(janus.__file__).with_name("janus_compose.mjs").as_uri())'],d).strip()
    assert str(venv) in actual
    print('Installed wheel:',exercise(d/'wheel-projection.mjs',actual))
