"""Pack source, install offline in an unrelated consumer, exercise the real SDK/CLI."""
import json,os,pathlib,shutil,subprocess,sys,tarfile,tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
def call(args,cwd,env):
    r=subprocess.run(list(map(str,args)),cwd=cwd,env=env,capture_output=True,text=True,timeout=90)
    assert r.returncode==0,(args,r.returncode,r.stderr)
    return r.stdout
JS=r"""
import fs from 'node:fs';
import {DatabaseSync} from 'node:sqlite';
import {bindJson,bindSqliteDocument,memoryProvider,client,version} from '@swirlcreative/janus';
import {memorySession,sqliteDocumentSession} from '@swirlcreative/janus/compose';
const [target,work]=process.argv.slice(2);
const check=(x,m)=>{if(!x)throw Error(m)};
check(version==='0.2.0-rc.16','version');
const c=await client(target);
const before=c.state(); const r=c.review(JSON.parse(fs.readFileSync(work+'/choices.json')),'grams','min');
check(r.winner!==null,'no choice');
const applied=await c.approveKeyed(r.id,r.winner,'consumer-adopt');
const receipt=await c.recover(r.id,'adopt','consumer-adopt');
check(applied.receipt===receipt.id,'receipt mismatch');
await c.close();
const app={
 view:s=>({revision:s.revision,stock:s.stock}),
 quote:(s,x)=>({ok:x.units<=s.stock,ship:x.units}),
 apply:(s,x)=>{s.previous=s.stock;s.stock-=x.units;s.revision++},
 undo:s=>{s.stock=s.previous;delete s.previous;s.revision++}
};
function exercise(s){
 const h=s.review([{units:3},{units:8}],'ship');
 const adopted=s.approveKeyed(h.id,h.winner,'adopt');
 const receipt=s.recover(h.id,'adopt','adopt');
 check(receipt.id===adopted.receipt&&receipt.state.stock===2,'direct recover');
 s.undoKeyed(h.id,'undo','adopt');
 const undone=s.recover(h.id,'undo','undo');
 check(undone.parent===receipt.id&&undone.state.stock===10,'direct reverse');
 try{s.recover(h.id,'adopt','not-original');throw Error('accepted bad key')}
 catch(e){check(e.message.includes('no matching confirmed receipt'),'wrong refusal')}
 const out={id:h.id,owner:s.owner,adopt:receipt,undo:undone};s.close();return out;
}
const initial={revision:0,stock:10};
const m=exercise(memoryProvider(initial,app));
const file=work+'/document.json';fs.writeFileSync(file,JSON.stringify(initial));
const j=exercise(await bindJson(file,app,{contract:'inventory/1',create:true}));
const db=new DatabaseSync(work+'/application.db');
db.exec("CREATE TABLE documents(id TEXT PRIMARY KEY,body TEXT NOT NULL)");
db.prepare("INSERT INTO documents VALUES(?,?)").run('stock',JSON.stringify(initial));
const q=exercise(await bindSqliteDocument(db,app,{table:'documents',id:'stock',contract:'inventory/1',create:true}));
// Use the installed Compose subpath on process memory and an existing SQLite row.
fs.writeFileSync(work+'/reduce.mjs','export default s=>s.stock-3');
fs.writeFileSync(work+'/score.mjs','export default s=>({remaining:s.stock})');
fs.writeFileSync(work+'/plan.json',JSON.stringify({schema:'compose.json/1',write:'stock',score:'score.mjs',metric:'remaining',order:'min',policies:{reduce:'reduce.mjs'}}));
db.prepare('INSERT INTO documents VALUES(?,?)').run('compose',JSON.stringify(initial));
const composePins=[];
for(const s of [memorySession(initial),sqliteDocumentSession(db,{table:'documents',id:'compose',create:true})]){
 const h=await s.compare(work+'/plan.json');composePins.push(h.pin);
 check(s.state().stock===10&&h.winner===1,'compose review');
 const a=s.approve(h.id,1,'compose-adopt');
 check(a.state.stock===7&&s.recover(h.id,'adopt','compose-adopt').id===a.id,'compose recovery');
 check(s.undo(h.id,'compose-undo','compose-adopt').state.stock===10,'compose reversal');
 s.close();
}
check(composePins[0]===composePins[1],'storage independent evidence');
db.close();
console.log(JSON.stringify({rid:r.id,owner:c.owner,before,receipt,m,j,q}));
"""
def main():
 with tempfile.TemporaryDirectory()as tmp:
    d=pathlib.Path(tmp);pack=d/'pack';pack.mkdir();consumer=d/'consumer';consumer.mkdir()
    env=dict(os.environ,npm_config_cache=str(d/'cache'),npm_config_offline='true',PYTHONDONTWRITEBYTECODE='1')
    manifest=json.loads(call(['npm','pack','--offline','--ignore-scripts','--pack-destination',pack,'--json'],ROOT,env))[0]
    assert manifest['version']=='0.2.0-rc.16'
    tar=pack/manifest['filename']
    with tarfile.open(tar)as t:
        names=set(t.getnames())
        assert {'package/LICENSE','package/NOTICE','package/sdk/NOTICE.md','package/sdk/janus','package/sdk/janus.py','package/sdk/janus.d.mts','package/sdk/janus_async_document.py','package/sdk/janus_intents.py','package/sdk/janus_intents.mjs','package/sdk/janus_intents.d.mts','package/sdk/compose_scenarios.mjs','package/sdk/janus_compose.d.mts'}<=names
        assert all(not n.endswith(('.so','.whl','.pyc','.pyz','.tgz')) and 'januspipe'not in n and '__pycache__'not in n for n in names)
        assert not any('sdk/blood/'in n or 'sdk/rust/'in n or '/.git/'in n for n in names)
        assert json.load(t.extractfile('package/package.json'))['exports']['./intents']=={'types':'./sdk/janus_intents.d.mts','import':'./sdk/janus_intents.mjs'}
    (consumer/'package.json').write_text('{"name":"consumer-test","private":true,"type":"module"}')
    call(['npm','install','--offline','--ignore-scripts','--no-audit','--no-fund',tar],consumer,env)
    cli=consumer/'node_modules/.bin/janus';sdk=consumer/'node_modules/@swirlcreative/janus/sdk'
    assert json.loads(call([cli,'version'],consumer,env))['version']=='0.2.0-rc.16'
    seed=consumer/'seed';shutil.copytree(ROOT/'examples/paint',seed)
    meta=json.loads(call([cli,'register',consumer/'registered',seed/'spec.json',seed/'seed.json'],consumer,env))
    target=consumer/'target.json';target.write_text(json.dumps(dict(schema='janus.target/1',owner=meta['owner'],project=str(consumer/'registered'))))
    (consumer/'run.mjs').write_text(JS)
    out=json.loads(call(['node',consumer/'run.mjs',target,seed],consumer,env))
    # A separate installed Python SDK reads and reverses the registered Node decision.
    code="""import json,sys
sys.path.insert(0,sys.argv[1])
import janus
target=sys.argv[2];rid=sys.argv[3]
with janus.client(target) as c:
 r=c.recover(rid,'adopt','consumer-adopt')
 c.undo_keyed(rid,'python-undo','consumer-adopt')
 print(json.dumps({'adopt':r,'undo':c.recover(rid,'undo','python-undo'),'state':c.state()}))
"""
    py=json.loads(call([sys.executable,'-IBS','-c',code,sdk,target,out['rid']],consumer,env))
    assert py['adopt']==out['receipt'] and py['undo']['parent']==out['receipt']['id']
    assert {k:v for k,v in py['state'].items()if k!='edition'}=={k:v for k,v in out['before'].items()if k!='edition'}
    for kind in ('json','sqlite'):
        project=consumer/('compose-'+kind)
        h=json.loads(call([cli,'compose','start',kind,project],consumer,env))
        rid=h['id'];index=h['winner'];descriptor=project/'project.json'
        applied=json.loads(call([cli,'compose','approve',descriptor,rid,index,'install-adopt'],consumer,env))
        receipt=json.loads(call([cli,'compose','recover',descriptor,rid,'adopt','install-adopt'],consumer,env))
        assert receipt==applied
        undone=json.loads(call([cli,'compose','undo',descriptor,rid,'install-undo','install-adopt'],consumer,env))
        assert undone['parent']==receipt['id']
    print('Offline npm source package:',manifest['filename'],manifest['entryCount'],'entries',manifest['size'],'bytes; installed CLI, ESM import, both Compose profiles, registered Node/Python recovery, three direct providers and installed memory/SQLite Compose PASS')
if __name__=='__main__':main()
