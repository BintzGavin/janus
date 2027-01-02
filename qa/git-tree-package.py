"""Exact offline npm package and native existing-tree consumer."""
import pathlib,os,shutil,subprocess,sys,tempfile,tarfile
R=pathlib.Path(__file__).resolve().parents[1]
def run(args,cwd,env):
    p=subprocess.run(list(map(str,args)),cwd=cwd,env=env,capture_output=True,text=True,timeout=120)
    assert p.returncode==0,(args,p.returncode,p.stdout,p.stderr)
    return p.stdout.strip()
if len(sys.argv)!=2:raise SystemExit('usage: git-tree-package.py /absolute/path/to/tsc')
tsc=pathlib.Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as td:
    d=pathlib.Path(td);env={**os.environ,'npm_config_cache':str(d/'cache'),'npm_config_offline':'true'}
    run(['npm','pack','--offline','--ignore-scripts','--pack-destination',d],R,env);archive,=d.glob('*.tgz')
    with tarfile.open(archive)as t:
        for n in ('janus_git_tree.mjs','janus_compose.mjs','janus_compose.d.mts','janus_storage_frame.mjs'):
            assert t.extractfile('package/sdk/'+n).read()==(R/'sdk'/n).read_bytes()
    (d/'package.json').write_text('{"name":"git-tree-consumer","private":true,"type":"module"}')
    run(['npm','install','--offline','--ignore-scripts','--no-audit','--no-fund',archive],d,env)
    f=d/'git-tree.mjs';f.write_text((R/'qa'/f.name).read_text().replace("'../sdk/janus_compose.mjs'","'@swirlcreative/janus/compose'"))
    shutil.copytree(R/'qa/git-tree-fixture',d/'git-tree-fixture')
    print(run(['node',f],d,env))
    print(run(['node',f,'--sha256'],d,env))
    types=d/'git-tree-types.mts';shutil.copyfile(R/'qa'/types.name,types)
    run(['node',tsc,'--strict','--noEmit','--module','NodeNext','--moduleResolution','NodeNext','--target','ES2022',types],d,env)
    print('Exact offline installed npm source, actual SHA1/SHA256 Git lifecycle, strict TypeScript positive and 3 negative controls PASS')
