import assert from 'node:assert/strict'
import {createServer} from 'node:http'
import {DatabaseSync} from 'node:sqlite'
import {mkdtempSync,readFileSync,rmSync,writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {createHash} from 'node:crypto'
import {performance} from 'node:perf_hooks'
const [sdk,out]=process.argv.slice(2)
const {asyncDocumentSession,sqliteProjectionStore,fetchDocumentStore,memorySession}=await import(pathToFileURL(resolve(sdk,'janus_compose.mjs')))
const jobs=[
 {app:'maintenance',transport:'sqlite',seed:573,rows:24,cycles:12},
 {app:'maintenance',transport:'sqlite',seed:573,rows:156,cycles:24},
 {app:'publishing',transport:'http',seed:920,rows:24,cycles:12},
 {app:'publishing',transport:'http',seed:920,rows:156,cycles:24},
 {app:'maintenance',transport:'sqlite',seed:78321,rows:109,cycles:17,held:true},
 {app:'publishing',transport:'http',seed:39276,rows:109,cycles:17,held:true},
]
function seedRows(job){
 let x=job.seed>>>0;const next=()=>((x=Math.imul(x,1664525)+1013904223>>>0)%1000)
 return Array.from({length:job.rows},(_,i)=>({id:String(i).padStart(5,'0'),weight:next()%19+1,cost:next()%5+1,done:0,label:job.held&&i%11===0?'café 東京 \0':job.app+'-'+i}))
}
const policy=(rule)=>'export default s=>{const eligible=s.items.filter(x=>!x.done);eligible.sort((a,b)=>'+rule+');const chosen=eligible[0]?.id;return s.items.map(x=>x.id===chosen?{...x,done:1}:x)}'
function planFor(job){
 const rules=job.app==='maintenance'?['b.weight-a.weight||a.cost-b.cost||a.id.localeCompare(b.id)','a.cost-b.cost||b.weight-a.weight||a.id.localeCompare(b.id)']:['b.weight*b.cost-a.weight*a.cost||a.id.localeCompare(b.id)','a.cost-b.cost||b.weight-a.weight||a.id.localeCompare(b.id)']
 return {schema:'compose.json/1',write:'items',metric:'value',order:'max',score:job.app==='maintenance'?'export default s=>({value:s.items.reduce((n,x)=>n+x.done*x.weight,0)})':'export default s=>({value:s.items.reduce((n,x)=>n+x.done*x.cost*x.weight,0)})',policies:{priority:policy(rules[0]),alternate:policy(rules[1])},routes:[['priority'],['alternate']]}
}
function oracle(job,rows){
 const pending=rows.filter(x=>!x.done)
 const a=[...pending].sort(job.app==='maintenance'?(a,b)=>b.weight-a.weight||a.cost-b.cost||a.id.localeCompare(b.id):(a,b)=>b.weight*b.cost-a.weight*a.cost||a.id.localeCompare(b.id))[0]
 const b=[...pending].sort((a,b)=>a.cost-b.cost||b.weight-a.weight||a.id.localeCompare(b.id))[0]
 const score=x=>job.app==='maintenance'?x.weight:x.weight*x.cost
 const chosen=score(a)>=score(b)?a:b
 return {index:score(a)>=score(b)?1:2,rows:rows.map(x=>x.id===chosen.id?{...x,done:1}:x)}
}
const frozen=jobs.map(j=>({job:j,seed:seedRows(j),plan:planFor(j)}))
const frozenHash=createHash('sha256').update(JSON.stringify(frozen)).digest('hex')
const results=[]
for(const x of frozen){
 const j=x.job,plan=x.plan,initial=x.seed
 const dir=mkdtempSync(join(tmpdir(),'janus-scale-')),file=join(dir,'app.db')
 let server,session,db,peer
 const sample=[]
 const total={reads:0,commits:0,providerMs:0,wireRequest:0,wireResponse:0}
 try{
  db=new DatabaseSync(file);db.exec('PRAGMA journal_mode=WAL;PRAGMA synchronous=FULL;CREATE TABLE resource(id TEXT PRIMARY KEY,revision INTEGER NOT NULL); CREATE TABLE item(resource TEXT,id TEXT,weight INTEGER,cost INTEGER,done INTEGER,label TEXT,PRIMARY KEY(resource,id)); CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY NOT NULL,body TEXT NOT NULL) STRICT, WITHOUT ROWID; INSERT INTO resource VALUES(\'main\',0),(\'other\',9);INSERT INTO item VALUES(\'other\',\'sentinel\',99,2,0,\'unchanged\');INSERT INTO janus_projection_journal VALUES(\'other\',\'{}\')')
  const insert=db.prepare('INSERT INTO item VALUES(?,?,?,?,?,?)')
  for(const row of initial)insert.run('main',row.id,row.weight,row.cost,row.done,row.label)
  peer=new DatabaseSync(file)
  function state(d){return {revision:d.prepare("SELECT revision FROM resource WHERE id='main'").get().revision,items:d.prepare("SELECT id,weight,cost,done,label FROM item WHERE resource='main' ORDER BY id COLLATE BINARY").all().map(x=>({...x}))}}
  const store=sqliteProjectionStore(db,{resource:'main',readState:state,writeState(d,n,p){
   assert.deepEqual(n.items.map(x=>x.id),p.items.map(x=>x.id))
   const write=d.prepare("UPDATE item SET done=? WHERE resource='main' AND id=?")
   for(let i=0;i<n.items.length;i++)if(n.items[i].done!==p.items[i].done)assert.equal(write.run(n.items[i].done,n.items[i].id).changes,1)
   assert.equal(d.prepare("UPDATE resource SET revision=? WHERE id='main'").run(n.revision).changes,1)
  }})
  let transport=store
  if(j.transport==='http'){
   server=createServer(async(req,res)=>{try{
    const chunks=[];for await(const b of req)chunks.push(b)
    const body=Buffer.concat(chunks);total.wireRequest+=body.length
    const x=JSON.parse(body),result=x.op==='read'?await store.read():await store.commit(...x.args)
    const text=JSON.stringify({result})+'\n';total.wireResponse+=Buffer.byteLength(text)
    res.writeHead(200,{'content-type':'application/x-ndjson'});res.end(text)
   }catch(e){res.writeHead(500);res.end();console.error(e)}})
   await new Promise(r=>server.listen(0,'127.0.0.1',r))
   transport=fetchDocumentStore('http://127.0.0.1:'+server.address().port+'/storage',{timeoutMs:30000})
  }
  const metrics={async read(){total.reads++;const t=performance.now();try{return await transport.read()}finally{total.providerMs+=performance.now()-t}},async commit(p,n){total.commits++;const t=performance.now();try{return await transport.commit(p,n)}finally{total.providerMs+=performance.now()-t}}}
  session=await asyncDocumentSession(metrics,{create:true});const owner=session.owner;let expected=initial,retained
  for(let i=0;i<j.cycles;i++){
   const prev={...total},t=performance.now(),chosen=oracle(j,expected)
   const review=await session.compare(plan)
   const compareMs=performance.now()-t
   assert.equal(review.winner,chosen.index)
   const compareReads=total.reads-prev.reads, compareCommits=total.commits-prev.commits
   const t2=performance.now();const receipt=await session.approve(review.id,chosen.index,'approve-'+i)
   const approveMs=performance.now()-t2
   expected=chosen.rows;assert.deepEqual(receipt.state,{revision:i+1,items:expected});assert.deepEqual(state(peer),receipt.state)
   if(!retained)retained={review,receipt,key:'approve-'+i}
   const body=peer.prepare("SELECT body FROM janus_projection_journal WHERE resource='main'").get().body
   sample.push({cycle:i+1,compareMs,approveMs,providerMs:total.providerMs-prev.providerMs,compareReads,compareCommits,reads:total.reads-prev.reads,commits:total.commits-prev.commits,wireRequest:total.wireRequest-prev.wireRequest,wireResponse:total.wireResponse-prev.wireResponse,journalBytes:Buffer.byteLength(body),pin:review.pin})
  }
  session.close();session=await asyncDocumentSession(metrics,{owner})
  assert.deepEqual(await session.recover(retained.review.id,'adopt',retained.key),retained.receipt)
  assert.equal((await session.history()).length,j.cycles)
  assert.deepEqual(state(peer),{revision:j.cycles,items:expected})
  assert.equal(peer.prepare("SELECT body FROM janus_projection_journal WHERE resource='other'").get().body,'{}')
  results.push({job:j,sample,finalStateHash:createHash('sha256').update(JSON.stringify(state(peer))).digest('hex')});console.log(j.app,j.rows,j.cycles,'PASS',sample.at(-1).journalBytes)
 }finally{try{session?.close()}catch{};if(server){server.closeAllConnections();await new Promise(r=>server.close(r))}peer?.close();db?.close();rmSync(dir,{recursive:true,force:true})}
}
writeFileSync(out,JSON.stringify({frozenHash,results},null,2)+'\n')
