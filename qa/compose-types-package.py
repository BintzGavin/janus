"""Pack and install the actual Janus npm package, strict compile, run emitted ESM.
Supply TSC to an installed TypeScript compiler. This test never fetches one.
"""
import json, os, pathlib, shutil, subprocess, tarfile, tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
RUNNER=r"""
import fs from 'node:fs';
import { DatabaseSync } from 'node:sqlite';
import { exercise } from './compose-types.mjs';
const seed={revision:4,stock:20,site:'warehouse'};
fs.writeFileSync('recipient.json',JSON.stringify(seed));
fs.mkdirSync('sources');
fs.writeFileSync('sources/reduce.mjs','export default s=>s.stock-3');
fs.writeFileSync('sources/score.mjs','export default s=>({remaining:s.stock,cost:20-s.stock})');
fs.writeFileSync('sources/plan.json',JSON.stringify({schema:'compose.json/1',write:'stock',score:'score.mjs',metric:'remaining',order:'min',policies:{reduce:'reduce.mjs'}}));
const db=new DatabaseSync('recipient.sqlite');
db.exec('CREATE TABLE documents(id TEXT PRIMARY KEY,body TEXT NOT NULL)');
db.prepare('INSERT INTO documents VALUES(?,?)').run('stock',JSON.stringify(seed));
try{
  await exercise('sources/plan.json','recipient.json',db,()=>fs.rmSync('sources',{recursive:true}));
  console.log('Compiled consumer runtime PASS: memory/file/SQLite/sync CAS/async CAS, archive source deletion, equal inline/file pins, direct extension without files, frontier, replay, keyed receipts, reversal, update, async reopen');
}finally{db.close()}
"""
def call(args,cwd,env):
    r=subprocess.run(list(map(str,args)),cwd=cwd,env=env,capture_output=True,text=True,timeout=120)
    if r.returncode:raise AssertionError((args,r.returncode,r.stdout,r.stderr))
    return r
def main():
    tsc=os.environ.get('TSC')or shutil.which('tsc')
    if not tsc:raise SystemExit('Strict TypeScript gate NOT RUN: supply installed TSC path')
    tsc=pathlib.Path(tsc).resolve()
    command=['node',tsc] if tsc.suffix=='.js' else [tsc]
    with tempfile.TemporaryDirectory()as tmp:
        d=pathlib.Path(tmp);pack=d/'pack';pack.mkdir();consumer=d/'consumer';consumer.mkdir()
        env=dict(os.environ,npm_config_cache=str(d/'cache'),npm_config_offline='true')
        manifest=json.loads(call(['npm','pack','--offline','--ignore-scripts','--pack-destination',pack,'--json'],ROOT,env).stdout)[0]
        tar=pack/manifest['filename']
        with tarfile.open(tar)as archive:
            names=set(archive.getnames())
            assert {'package/sdk/janus.d.mts','package/sdk/janus_compose.d.mts','package/sdk/janus_compose.mjs','package/sdk/janus_intents.mjs','package/sdk/janus_intents.d.mts'}<=names
            exports=json.load(archive.extractfile('package/package.json'))['exports']
            assert exports['.']=={'types':'./sdk/janus.d.mts','import':'./sdk/janus.mjs'}
            assert list(exports['./compose'].items())==[('types','./sdk/janus_compose.d.mts'),('import','./sdk/janus_compose.mjs')]
            assert exports['./intents']=={'types':'./sdk/janus_intents.d.mts','import':'./sdk/janus_intents.mjs'}
        (consumer/'package.json').write_text('{"name":"typed-consumer","private":true,"type":"module"}')
        call(['npm','install','--offline','--ignore-scripts','--no-audit','--no-fund',tar],consumer,env)
        shutil.copy(ROOT/'qa/compose-types.mts',consumer/'compose-types.mts')
        (consumer/'run.mjs').write_text(RUNNER)
        print('Offline npm package, root and typed Compose export PASS:',manifest['entryCount'],'entries',manifest['size'],'bytes',flush=True)
        print('Compiler:',call([*command,'--version'],consumer,env).stdout.strip(),flush=True)
        strict=['--strict','--module','NodeNext','--moduleResolution','NodeNext','--target','ES2022']
        call([*command,*strict,'--noEmit','compose-types.mts'],consumer,env)
        count=(consumer/'compose-types.mts').read_text().count('// @ts-expect-error')
        print('Strict tsc positive and',count,'expected-failure controls PASS',flush=True)
        call([*command,*strict,'--noEmitOnError','compose-types.mts'],consumer,env)
        print(call(['node','run.mjs'],consumer,env).stdout.strip(),flush=True)
if __name__=='__main__':main()
