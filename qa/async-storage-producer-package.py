"""Offline installed async Python owner and Node Compose consumer with disk SQLite."""
import os,pathlib,subprocess,sys,tempfile,zipfile,shutil,tarfile,sqlite3,json
R=pathlib.Path(__file__).resolve().parents[1]
def run(args,cwd,env=None):
    p=subprocess.run(list(map(str,args)),cwd=cwd,capture_output=True,text=True,timeout=120,env={**os.environ,'PIP_NO_INDEX':'1','PIP_DISABLE_PIP_VERSION_CHECK':'1','PIP_NO_CACHE_DIR':'1','npm_config_offline':'true',**(env or {})})
    assert p.returncode==0,(args,p.returncode,p.stdout,p.stderr)
    return p.stdout
with tempfile.TemporaryDirectory(prefix='janus-async-installed-') as td:
    d=pathlib.Path(td);pack=d/'pack';pack.mkdir();env={'npm_config_cache':str(d/'cache')}
    run(['npm','pack','--offline','--ignore-scripts','--pack-destination',pack],R,env)
    npm,=pack.glob('*.tgz');(d/'package.json').write_text('{"name":"async-wire-owner-consumer","private":true,"type":"module"}')
    with tarfile.open(npm) as t:assert t.extractfile('package/sdk/janus_storage_handler.py').read()==(R/'sdk/janus_storage_handler.py').read_bytes()
    run(['npm','install','--offline','--ignore-scripts','--no-audit','--no-fund',npm],d,env)
    src=d/'source';src.mkdir();(src/'sdk').mkdir()
    for n in ('pyproject.toml','README.md','LICENSE','NOTICE','RESIDENT-STDIO.md'):shutil.copyfile(R/n,src/n)
    for p in (R/'sdk').iterdir():
        if p.is_file() and p.suffix in ('.py','.mjs','.json','.mts','.md','.portal'):shutil.copyfile(p,src/'sdk'/p.name)
    run([sys.executable,'-m','pip','wheel','--no-index','--no-deps','--no-build-isolation','--wheel-dir',pack,src],d)
    wheel,=pack.glob('*.whl')
    with zipfile.ZipFile(wheel) as z:assert z.read('swirlcreative_janus_source/janus_storage_handler.py')==(R/'sdk/janus_storage_handler.py').read_bytes()
    venv=d/'venv';run([sys.executable,'-m','venv','--without-pip',venv],d);py=venv/'bin/python';run([sys.executable,'-m','pip','--python',py,'install','--no-index','--no-deps',wheel],d)
    qa=d/'qa';qa.mkdir();f=qa/'async-storage-producer.py';s=(R/'qa'/f.name).read_text().replace("sys.path.insert(0,'sdk')\n",'').replace('from janus_document import','from swirlcreative_janus_source.janus_document import').replace('from janus_storage_handler import','from swirlcreative_janus_source.janus_storage_handler import').replace("sqlite3.connect(':memory:')","sqlite3.connect('durable-app.sqlite')");f.write_text(s)
    f=qa/'async-storage-producer.mjs';s=(R/'qa'/f.name).read_text().replace("'../sdk/janus_compose.mjs'","'@swirlcreative/janus/compose'").replace("'../sdk/janus_storage_wire.mjs'",repr((d/'node_modules/@swirlcreative/janus/sdk/janus_storage_wire.mjs').as_uri())).replace("spawn('python3'",f'spawn({str(py)!r}');f.write_text(s)
    output=run(['node',f],d);result=json.loads(output.strip());assert result['reversedRevision']==5 and result['stats']['lost'] and result['sent']==19
    with sqlite3.connect(d/'durable-app.sqlite')as db:
        data=json.loads(db.execute('SELECT body FROM app WHERE id=?',('work',)).fetchone()[0]);assert data['revision']==5 and data['slots']==[2,4] and data['audit']['tags']==['original','external'] and data['nullable'] is None
        assert db.execute('SELECT body FROM app WHERE id=?',('other',)).fetchone()[0]=='{"immutable":true}'
    print('Exact offline npm and wheel, actual installed cross-process async SQLite lifecycle, durable reopen and untouched other row PASS')
