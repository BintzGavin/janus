import assert from 'node:assert/strict'
import {DatabaseSync} from 'node:sqlite'
import {createServer} from 'node:http'
import {Readable} from 'node:stream'
import {spawn} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import {mkdtempSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {asyncDocumentSession,sqliteTableProjectionStore,fetchDocumentStore} from '../sdk/janus_compose.mjs'
import {fetchStorageHandler,STORAGE_LIMIT} from '../sdk/janus_fetch_handler.mjs'

const encode=new TextEncoder(),wire=(op,args)=>encode.encode(JSON.stringify({op,args})+'\n')
const media={'content-type':'application/x-ndjson'},url='https://fixture.invalid/storage'
const read=wire('read',[]),body=(chunks,options={})=>new ReadableStream({start(c){for(const x of chunks)c.enqueue(x);if(options.end!==false)c.close()},cancel(){options.cancel?.()}})
function request(data=read,{method='POST',headers={},signal,route=url}={}){
  return new Request(route,{method,headers:{...media,...headers},...(method==='GET'?{}:{body:data,duplex:'half'}),signal})
}
const response=async(r,status=200)=>{
  assert.equal(r.status,status);assert.equal(r.headers.get('cache-control'),'no-store')
  if(status!==200){assert.equal(await r.text(),'');return null}
  assert.equal(r.headers.get('content-type'),'application/x-ndjson')
  const text=await r.text();assert.equal(text.split('\n').length,2)
  return JSON.parse(text).result
}
const scratch=process.argv.includes('--disk')?mkdtempSync(join(tmpdir(),'janus-fetch-route-')):null
const file=scratch?join(scratch,'app.db'):':memory:'
const db=new DatabaseSync(file)
if(scratch)db.exec('PRAGMA journal_mode=WAL;PRAGMA synchronous=FULL')
db.exec(`
CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT, WITHOUT ROWID;
CREATE TABLE depots(id TEXT PRIMARY KEY,rev INTEGER NOT NULL);
CREATE TABLE inventory(depot TEXT,id TEXT,qty INTEGER NOT NULL,allocated INTEGER NOT NULL CHECK(allocated BETWEEN 0 AND qty),PRIMARY KEY(depot,id));
CREATE TABLE teams(id TEXT PRIMARY KEY,rev INTEGER NOT NULL);
CREATE TABLE jobs(team TEXT,id TEXT,priority INTEGER NOT NULL,assigned TEXT,PRIMARY KEY(team,id));
INSERT INTO depots VALUES('west',0),('east',7);
INSERT INTO inventory VALUES('west','A',10,0),('west','B',8,0),('east','A',90,9);
INSERT INTO teams VALUES('repair',0),('other',5);
INSERT INTO jobs VALUES('repair','A',12,NULL),('repair','B',5,NULL),('other','A',99,'other');
INSERT INTO janus_projection_journal VALUES('unrelated','{"preserve":true}');
`)
const fixtures={
  inventory:{token:'fixture-inventory',table:'inventory',scope:'depot',value:'west',revision:'depots',fields:['id','qty','allocated'],writable:['allocated'],
    score:'export default s=>({score:s.rows.reduce((n,x)=>n+x.allocated,0)})',
    alternatives:{careful:2,large:4},policy:n=>'export default s=>s.rows.map(x=>({...x,allocated:'+n+'}))',
    untouched:()=>db.prepare("SELECT * FROM inventory WHERE depot='east'").all(),
    mutate:()=>db.exec("UPDATE inventory SET qty=11 WHERE depot='west' AND id='A'"),
    expected:rows=>rows.map(r=>({...r,allocated:2}))},
  jobs:{token:'fixture-jobs',table:'jobs',scope:'team',value:'repair',revision:'teams',fields:['id','priority','assigned'],writable:['assigned'],
    score:'export default s=>({score:s.rows.reduce((n,x)=>n+(x.assigned?x.priority:0),0)})',
    alternatives:{careful:'B',large:'A'},policy:n=>'export default s=>s.rows.map(x=>({...x,assigned:x.id==='+JSON.stringify(n)+'?"crew":null}))',
    untouched:()=>db.prepare("SELECT * FROM jobs WHERE team='other'").all(),
    mutate:()=>db.exec("UPDATE jobs SET priority=13 WHERE team='repair' AND id='A'"),
    expected:rows=>rows.map(r=>({...r,assigned:r.id==='B'?'crew':null}))}
}
const stats={authorize:0,read:0,commit:0},stores=new Map();let onCommit=null
for(const [name,f] of Object.entries(fixtures)){
  const storage=sqliteTableProjectionStore(db,{resource:name,revision:{table:f.revision,keyColumn:'id',key:f.value,column:'rev'},collections:{rows:{table:f.table,scopeColumn:f.scope,scopeValue:f.value,keyColumn:'id',fields:f.fields,writable:f.writable}}})
  stores.set(name,{async read(){stats.read++;const p=await storage.read();if(p.meta===undefined){const {meta,...rest}=p;return rest}return p},async commit(p,n){stats.commit++;const ok=await storage.commit(p,n);if(ok&&onCommit){const fn=onCommit;onCommit=null;fn()}return ok}})
}
const authorize=async ctx=>{
  stats.authorize++;assert.equal(ctx.method,'POST');assert.equal('body' in ctx,false)
  const name=new URL(ctx.url).pathname.slice(1)
  return fixtures[name]?.token===ctx.headers.get('authorization')?stores.get(name):null
}
const dispatch=(r,opts={})=>fetchStorageHandler(r,{authorize,...opts})
const snap=()=>JSON.stringify([stats.read,stats.commit,db.prepare('SELECT * FROM janus_projection_journal ORDER BY resource').all()])
const auth={authorization:fixtures.inventory.token},route='https://fixture.invalid/inventory'
const refused=async(r,status,opts)=>{const before=snap();await response(await dispatch(r,opts),status);assert.equal(snap(),before)}
try{
  // Actual WHATWG streams: complete, split into single bytes, canceled partial
  // body, wrong authority (including resource path), type/framing/length caps.
  await refused(request(read,{route,headers:{authorization:'wrong'}}),403)
  await refused(request(read,{route,headers:auth}),503,{authorize:()=>{throw Error('private authorization detail')}})
  await refused(request(read,{route:'https://fixture.invalid/jobs',headers:auth}),403)
  await refused(request(read,{method:'GET',route,headers:auth}),405)
  await refused(request(read,{route,headers:{...auth,'content-type':'application/json'}}),415)
  await refused(request(read,{route,headers:{...auth,'content-encoding':'gzip'}}),415)
  await refused(request(read,{route,headers:{...auth,'content-length':'8388609'}}),413)
  await refused(request(read,{route,headers:{...auth,'content-length':'1'}}),400)
  await refused(request(read,{route,headers:{...auth,'content-length':String(read.length+1)}}),400)
  await refused(request(read,{route,headers:{...auth,'content-length':String(read.length),'transfer-encoding':'chunked'}}),400)
  await refused(request(encode.encode('{"op":"read","op":"read","args":[]}\n'),{route,headers:auth}),400)
  await refused(request(new Uint8Array([255,10]),{route,headers:auth}),400)
  await refused(request(new Uint8Array(STORAGE_LIMIT+1),{route,headers:auth}),413)
  let canceled=0
  await refused(request(body([read.slice(0,2)],{end:false,cancel:()=>canceled++}),{route,headers:auth}),408,{inputTimeoutMs:20})
  assert.equal(canceled,1)
  const ac=new AbortController();ac.abort();await refused(request(read,{route,headers:auth,signal:ac.signal}),408)
  let authorizeFinished=false
  await refused(request(read,{route,headers:auth}),408,{inputTimeoutMs:20,authorize:async ctx=>{await new Promise(r=>setTimeout(r,50));authorizeFinished=ctx.signal.aborted;return stores.get('inventory')}})
  await new Promise(r=>setTimeout(r,60));assert.equal(authorizeFinished,true)
  let deniedCancel=0;await refused(request(body([],{end:false,cancel:()=>deniedCancel++}),{route,headers:{authorization:'wrong'}}),403);assert.equal(deniedCancel,1)
  const initial=await response(await dispatch(request(body([...read].map(x=>new Uint8Array([x]))),{route,headers:auth})))
  assert.equal(initial.state.revision,0)
  // Real normalized application transactions; loss after actual durable logical
  // commit, original-key recovery, reversal, same revision external edit.
  for(const [name,f] of Object.entries(fixtures)){
    const endpoint='https://fixture.invalid/'+name,headers={authorization:f.token}
    let activeController
    const transport={async read(){return call('read',[])},async commit(p,n){return call('commit',[p,n])}}
    const call=async(op,args)=>{
      const controller=new AbortController();activeController=controller
      const result=await dispatch(request(wire(op,args),{route:endpoint,headers,signal:controller.signal}))
      if(result.status!==200)throw Error('storage HTTP response not confirmed')
      return response(result)
    }
    const original=await transport.read(),other=JSON.stringify(f.untouched())
    let session=await asyncDocumentSession(transport,{create:true}),owner=session.owner
    const plan={schema:'compose.json/1',write:'rows',metric:'score',order:'max',score:f.score,
      policies:Object.fromEntries(Object.entries(f.alternatives).map(([k,v])=>[k,f.policy(v)])),routes:[['careful'],['large']]}
    let r=await session.compare(plan);assert.equal(r.winner,2);assert.equal((await session.state()).revision,0)
    f.mutate();const live=await session.state();await assert.rejects(session.approve(r.id,1,'stale'))
    r=await session.compare(plan)
    const staleSnapshot=await transport.read()
    session.close();session=await asyncDocumentSession(transport,{owner})
    onCommit=name==='inventory'?()=>activeController.abort():()=>{throw Error('private postcommit detail')}
    const count=stats.commit
    await assert.rejects(session.approve(r.id,1,'original-key'),/uncertain/);assert.equal(stats.commit,count+1)
    await assert.rejects(session.approve(r.id,1,'different-key'),/uncertain/);assert.equal(stats.commit,count+1)
    const receipt=await session.recover(r.id,'adopt','original-key')
    assert.deepEqual(receipt.state,{revision:1,rows:f.expected(live.rows)})
    assert.equal(await transport.commit(staleSnapshot,{state:staleSnapshot.state,meta:staleSnapshot.meta}),false)
    session.close();session=await asyncDocumentSession(transport,{owner})
    assert.deepEqual(await session.recover(r.id,'adopt','original-key'),receipt)
    const undo=await session.undo(r.id,'undo-key','original-key')
    assert.equal(undo.parent,receipt.id);assert.deepEqual(undo.state,{...live,revision:2})
    assert.equal(JSON.stringify(f.untouched()),other);session.close()
    console.log(name,'actual normalized app owner, nonwinner, lost postcommit response, exact recovery and reversal PASS')
  }
  assert.equal(db.prepare("SELECT body FROM janus_projection_journal WHERE resource='unrelated'").get().body,'{"preserve":true}')
  console.log('native Fetch Request/Response stream authorization, cap, EOF, abort/deadline, actual app transaction PASS',JSON.stringify(stats))
  if(process.argv.includes('--loopback')){
    const server=createServer(async(req,res)=>{
      const c=new AbortController();req.on('aborted',()=>c.abort());res.on('close',()=>{if(!res.writableEnded)c.abort()})
      try{
        const r=new Request('http://127.0.0.1:'+server.address().port+req.url,{method:req.method,headers:req.headers,body:Readable.toWeb(req),duplex:'half',signal:c.signal})
        const out=await dispatch(r)
        if(c.signal.aborted)return
        res.writeHead(out.status,Object.fromEntries(out.headers))
        res.end(Buffer.from(await out.arrayBuffer()))
      }catch{if(!res.headersSent)res.writeHead(500);res.end()}
    })
    try{
      await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(0,'127.0.0.1',resolve)})
      const endpoint='http://127.0.0.1:'+server.address().port+'/inventory'
      const transport=fetchDocumentStore(endpoint,{headers:auth})
      const pair=await transport.read();assert.equal(pair.state.revision,2)
      const owner=pair.meta.owner,s=await asyncDocumentSession(transport,{owner})
      const r=await s.compare({schema:'compose.json/1',write:'rows',metric:'score',order:'max',score:fixtures.inventory.score,policies:{one:fixtures.inventory.policy(1)},routes:[['one']]})
      const receipt=await s.approve(r.id,1,'loopback-choice');assert.equal(receipt.state.revision,3);assert.deepEqual(await s.recover(r.id,'adopt','loopback-choice'),receipt)
      const u=await s.undo(r.id,'loopback-undo','loopback-choice');assert.equal(u.parent,receipt.id);s.close()
      const s2=await asyncDocumentSession(transport,{owner})
      const r2=await s2.compare({schema:'compose.json/1',write:'rows',metric:'score',order:'max',score:fixtures.inventory.score,policies:{one:fixtures.inventory.policy(1),two:fixtures.inventory.policy(2)},routes:[['one'],['two']]})
      assert.equal(r2.winner,2)
      const pyCode=`import asyncio,json,sys
sys.path.insert(0,sys.argv[1])
from janus_http_store import HttpDocumentStore
from compose_async_document_client import async_compose_document_client
async def main():
 s=await async_compose_document_client(HttpDocumentStore(sys.argv[2],headers={'authorization':sys.argv[3]}),owner=sys.argv[4])
 try:
  a=await s.approve(sys.argv[5],1,'python-choice')
  assert a==await s.recover(sys.argv[5],'adopt','python-choice')
  u=await s.undo(sys.argv[5],'python-undo','python-choice')
  print(json.dumps([a,u]))
 finally:s.close()
asyncio.run(main())`
      const python=spawn(process.env.JANUS_TEST_PYTHON??'python3',['-B','-c',pyCode,fileURLToPath(new URL('../sdk',import.meta.url)),endpoint,auth.authorization,owner,r2.id],{stdio:['ignore','pipe','pipe']})
      const stdout=[],stderr=[];python.stdout.on('data',x=>stdout.push(x));python.stderr.on('data',x=>stderr.push(x))
      await new Promise((resolve,reject)=>{python.once('error',reject);python.once('close',code=>code===0?resolve():reject(Error(Buffer.concat(stderr).toString())));const t=setTimeout(()=>{python.kill();reject(Error('Python fixture deadline'))},15000);python.once('close',()=>clearTimeout(t))})
      const [pa,pu]=JSON.parse(Buffer.concat(stdout).toString());assert.equal(pa.input.index,1);assert.equal(pu.parent,pa.id)
      assert.deepEqual(await s2.recover(r2.id,'adopt','python-choice'),pa);assert.deepEqual(await s2.recover(r2.id,'undo','python-undo'),pu);s2.close()
      console.log('actual loopback HTTP + existing Node/Python consumers exact application approval/recovery/reversal PASS')
    }finally{server.closeAllConnections();await new Promise(r=>server.close(r))}
  }
  if(scratch){
    const reopened=new DatabaseSync(file,{readOnly:true});try{
      assert.equal(reopened.prepare("SELECT rev FROM depots WHERE id='west'").get().rev,process.argv.includes('--loopback')?6:2)
      assert.equal(reopened.prepare("SELECT rev FROM teams WHERE id='repair'").get().rev,2)
      assert.equal(reopened.prepare("SELECT body FROM janus_projection_journal WHERE resource='unrelated'").get().body,'{"preserve":true}')
      assert.equal(reopened.prepare('SELECT count(*) n FROM janus_projection_journal').get().n,3)
      console.log('file-backed SQLite independent connection persisted both owners and unrelated journal PASS')
    }finally{reopened.close()}
  }
}finally{db.close();if(scratch)rmSync(scratch,{recursive:true,force:true})}
