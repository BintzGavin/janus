import assert from 'node:assert/strict'
import {createServer} from 'node:http'
import {DatabaseSync} from 'node:sqlite'
import {mkdtempSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {asyncDocumentSession,memorySession,sqliteProjectionStore,fetchDocumentStore} from '../sdk/janus_compose.mjs'
const dir=mkdtempSync(join(tmpdir(),'janus-http-')),file=join(dir,'theatre.db')
let db,peer,server,s,mode='normal',sinkCalls=0,commitCalls=0,bodyClosed=false
const secret='Bearer fixture-only-not-a-real-secret',resource='evening'
const plan={schema:'compose.json/1',write:'rows',metric:'admitted',order:'max',score:'export default s=>({admitted:s.rows.reduce((n,x)=>n+x.sold,0)})',policies:{small:'export default s=>s.rows.map(x=>({...x,available:x.available-1,sold:x.sold+1}))',large:'export default s=>s.rows.map(x=>({...x,available:x.available-2,sold:x.sold+2}))'},routes:[['small'],['large']]}
function state(d){return {revision:d.prepare('SELECT revision FROM shows WHERE id=?').get(resource).revision,rows:d.prepare('SELECT section,available,sold FROM seats WHERE show_id=? ORDER BY section COLLATE BINARY').all(resource).map(r=>({...r}))}}
try{
 db=new DatabaseSync(file);db.exec(`PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL; CREATE TABLE shows(id TEXT PRIMARY KEY,revision INTEGER NOT NULL);CREATE TABLE seats(show_id TEXT,section TEXT,available INTEGER NOT NULL CHECK(available>=0),sold INTEGER NOT NULL CHECK(sold>=0),PRIMARY KEY(show_id,section));CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY NOT NULL,body TEXT NOT NULL) STRICT, WITHOUT ROWID;INSERT INTO shows VALUES('evening',0),('matinee',7);INSERT INTO seats VALUES('evening','balcony',12,2),('evening','floor',8,4),('matinee','floor',20,6);INSERT INTO janus_projection_journal VALUES('other','{"leave":"alone"}');`)
 peer=new DatabaseSync(file)
 const app=sqliteProjectionStore(db,{resource,readState:state,writeState(d,n,p){
   assert.deepEqual(n.rows.map(x=>x.section),p.rows.map(x=>x.section))
   for(const r of n.rows){assert.equal(d.prepare('UPDATE seats SET available=?,sold=? WHERE show_id=? AND section=?').run(r.available,r.sold,resource,r.section).changes,1);if(mode==='before')throw Error('injected failure after real first update')}
   assert.equal(d.prepare('UPDATE shows SET revision=? WHERE id=?').run(n.revision,resource).changes,1)
 }})
 server=createServer(async(req,res)=>{
  try{
   if(req.url==='/sink'){sinkCalls++;res.writeHead(200,{'content-type':'application/x-ndjson'});return res.end('{"result":true}\n')}
   if(req.url!=='/storage'||req.method!=='POST'||req.headers.authorization!==secret){res.writeHead(401);return res.end()}
   if(mode==='redirect'){res.writeHead(307,{location:'/sink'});return res.end()}
   let size=0;const chunks=[];for await(const chunk of req){size+=chunk.length;if(size>8*1024*1024)throw Error('request cap');chunks.push(chunk)}
   const row=JSON.parse(Buffer.concat(chunks,size).toString('utf8'))
   if(mode==='oversize'){res.writeHead(200,{'content-type':'application/x-ndjson'});return res.end(Buffer.alloc(8*1024*1024+1,120))}
   if(mode==='malformed'){res.writeHead(200,{'content-type':'application/x-ndjson'});return res.end('{"result": bad secret content}\n')}
   if(mode==='slow'){res.writeHead(200,{'content-type':'application/x-ndjson'});res.on('close',()=>{bodyClosed=true});res.write('{"result":');return}
   let result
   if(row.op==='read'&&row.args.length===0)result=await app.read()
   else if(row.op==='commit'&&row.args.length===2){commitCalls++;result=await app.commit(...row.args);if(result&&mode==='after')return req.socket.destroy()}
   else throw Error('unknown operation')
   res.writeHead(200,{'content-type':'application/x-ndjson'})
   if(mode==='duplicate'&&row.op==='commit'&&result)return res.end('{"result":true,"result":false}\n')
   res.end(JSON.stringify({result})+'\n')
  }catch{if(!res.headersSent)res.writeHead(500);res.end()}
 })
 await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(0,'127.0.0.1',resolve)})
 const endpoint=`http://127.0.0.1:${server.address().port}/storage`,base=fetchDocumentStore(endpoint,{headers:{authorization:secret}})
 const journal=()=>peer.prepare('SELECT body FROM janus_projection_journal WHERE resource=?').get(resource)?.body
 const unrelated=()=>[...peer.prepare("SELECT * FROM shows WHERE id='matinee'").all(),...peer.prepare("SELECT * FROM seats WHERE show_id='matinee'").all(),...peer.prepare("SELECT * FROM janus_projection_journal WHERE resource='other'").all()].map(x=>({...x}))
 const initial=state(peer),untouched=unrelated();let intercept=null
 const wrapped={read:base.read,async commit(p,n){if(intercept){const fn=intercept;intercept=null;fn()}return base.commit(p,n)}}
 s=await asyncDocumentSession(wrapped,{create:true});const owner=s.owner
 const first=await s.compare(plan),mem=memorySession(initial);assert.equal(first.pin,(await mem.compare(plan)).pin);mem.close();assert.equal(first.winner,2);assert.deepEqual(state(peer),initial)
 const evidence=await s.evidence(first.id);assert.deepEqual(evidence.variants[1].draft,[{section:'balcony',available:11,sold:3},{section:'floor',available:7,sold:5}]);assert.deepEqual(evidence.variants[2].draft,[{section:'balcony',available:10,sold:4},{section:'floor',available:6,sold:6}])
 const old=journal(),count=commitCalls;intercept=()=>peer.exec("UPDATE seats SET available=13 WHERE show_id='evening' AND section='balcony'")
 await assert.rejects(s.compare(plan,{reuse:false}),/document changed/);assert.equal(commitCalls,count+1);assert.equal(journal(),old);await assert.rejects(s.approve(first.id,1,'stale'),/state changed|review changed|stale/)
 const live=state(peer),fresh=await s.compare(plan);assert.notEqual(fresh.pin,first.pin);s.close()
 const before=journal();s=await asyncDocumentSession(base,{owner});mode='before'
 let n=commitCalls;await assert.rejects(s.approve(fresh.id,1,'rolled-back'),/outcome uncertain/);assert.equal(commitCalls,n+1);assert.deepEqual(state(peer),live);assert.equal(journal(),before)
 mode='normal';await assert.rejects(s.recover(fresh.id,'adopt','rolled-back'),/no matching/);await assert.rejects(s.update(x=>{x.revision++}),/outcome uncertain/);s.close()
 s=await asyncDocumentSession(base,{owner});mode='after';n=commitCalls;await assert.rejects(s.approve(fresh.id,1,'original-choice'),/outcome uncertain/);assert.equal(commitCalls,n+1)
 const committed=state(peer);assert.deepEqual(committed,{revision:1,rows:[{section:'balcony',available:12,sold:3},{section:'floor',available:7,sold:5}]})
 mode='normal';const receipt=await s.recover(fresh.id,'adopt','original-choice');assert.equal(receipt.input.index,1);assert.deepEqual(receipt.state,committed);assert.deepEqual(receipt,JSON.parse(journal()).reviews.find(r=>r.id===fresh.id).adopt);await assert.rejects(s.update(x=>{x.revision++}),/outcome uncertain/);s.close()
 await assert.rejects(asyncDocumentSession(base,{owner:'wrong-owner'}),/different owner/);s=await asyncDocumentSession(base,{owner});assert.deepEqual(await s.recover(fresh.id,'adopt','original-choice'),receipt);await assert.rejects(s.recover(fresh.id,'adopt','wrong'),/no matching/)
 mode='duplicate';n=commitCalls;await assert.rejects(s.undo(fresh.id,'reversal','original-choice'),/outcome uncertain/);assert.equal(commitCalls,n+1)
 mode='normal';const undone=await s.recover(fresh.id,'undo','reversal');assert.equal(undone.parent,receipt.id);assert.deepEqual(state(peer),{...live,revision:2});assert.deepEqual(unrelated(),untouched);s.close()
 assert.throws(()=>fetchDocumentStore('http://example.invalid/'),/HTTPS/);assert.throws(()=>fetchDocumentStore('https://u:p@example.invalid/'),/HTTPS/)
 assert.throws(()=>fetchDocumentStore(endpoint,{headers:{authorization:'SECRET\ninvalid'}}),e=>e.message==='invalid storage headers'&&!String(e).includes('SECRET'))
 mode='redirect';await assert.rejects(base.read(),e=>!String(e).includes(secret));assert.equal(sinkCalls,0)
 mode='normal';await assert.rejects(fetchDocumentStore(endpoint,{headers:{authorization:'wrong-secret'}}).read(),e=>/not 200/.test(e.message)&&!String(e).includes('wrong-secret'))
 mode='malformed';await assert.rejects(base.read(),e=>e.message==='invalid storage HTTP reply'&&!String(e).includes('secret content'))
 mode='oversize';await assert.rejects(base.read(),/exceeds/)
 mode='slow';const start=performance.now();await assert.rejects(fetchDocumentStore(endpoint,{headers:{authorization:secret},timeoutMs:500}).read());assert.ok(performance.now()-start<2500)
 for(let i=0;i<100&&!bodyClosed;i++)await new Promise(r=>setTimeout(r,10));assert.equal(bodyClosed,true)
 console.log('HTTP application storage: real normalized theatre CAS + journal; exact evidence, conflict, rollback, lost postcommit socket, duplicate undo ACK, recovery, header/redirect/cap/body-deadline PASS')
}finally{try{s?.close()}catch{};if(server){server.closeAllConnections();await new Promise(r=>server.close(r))}peer?.close();db?.close();rmSync(dir,{recursive:true,force:true})}
