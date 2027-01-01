import assert from 'node:assert/strict'
import {createServer} from 'node:http'
import {DatabaseSync} from 'node:sqlite'
import {mkdtempSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {fileURLToPath} from 'node:url'
import {spawnSync} from 'node:child_process'
import {asyncDocumentSession,memorySession,executableDocumentStore,fetchDocumentStore,handleStorageFrame} from '../sdk/janus_compose.mjs'
import {STORAGE_LIMIT as LIMIT} from '../sdk/janus_storage_wire.mjs'
import {openWarehouse} from '../examples/executable-storage/warehouse.mjs'
const script=fileURLToPath(new URL('../examples/executable-storage/warehouse.mjs',import.meta.url))
const py=fileURLToPath(new URL('../examples/executable-storage/warehouse.py',import.meta.url))
const dir=mkdtempSync(join(tmpdir(),'janus-node-storage-')),file=join(dir,'warehouse.db')
const plan={schema:'compose.json/1',write:'inventory',metric:'reserved',order:'max',score:'export default s=>({reserved:s.inventory.reduce((n,x)=>n+x.reserved,0)})',policies:{small:'export default s=>s.inventory.map(x=>({...x,available:x.available-(x.sku==="A"?2:1),reserved:x.reserved+(x.sku==="A"?2:1)}))',large:'export default s=>s.inventory.map(x=>({...x,available:x.available-(x.sku==="A"?4:2),reserved:x.reserved+(x.sku==="A"?4:2)}))'},routes:[['small'],['large']]}
let peer,s,server,httpApp
try{
 peer=new DatabaseSync(file)
 peer.exec(`PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL; CREATE TABLE warehouses(id TEXT PRIMARY KEY, revision INTEGER NOT NULL);CREATE TABLE bins(warehouse TEXT,sku TEXT,available INTEGER NOT NULL CHECK(available>=0),reserved INTEGER NOT NULL CHECK(reserved>=0),PRIMARY KEY(warehouse,sku));CREATE TABLE journal(resource TEXT PRIMARY KEY NOT NULL,body TEXT NOT NULL) STRICT, WITHOUT ROWID;INSERT INTO warehouses VALUES('west',0),('east',11);INSERT INTO bins VALUES('west','A',8,0),('west','B',5,0),('east','A',60,3);INSERT INTO journal VALUES('unrelated','{"leave":"alone"}');`)
 const state=()=>({revision:peer.prepare("SELECT revision FROM warehouses WHERE id='west'").get().revision,inventory:peer.prepare("SELECT sku,available,reserved FROM bins WHERE warehouse='west' ORDER BY sku").all().map(x=>({...x}))})
 const journal=()=>peer.prepare("SELECT body FROM journal WHERE resource='west'").get()?.body
 const unrelated=()=>[...peer.prepare("SELECT * FROM warehouses WHERE id='east'").all(),...peer.prepare("SELECT * FROM bins WHERE warehouse='east'").all(),...peer.prepare("SELECT * FROM journal WHERE resource='unrelated'").all()].map(x=>({...x}))
 const initial=state(),untouched=unrelated()
 const node=(mode='normal',timeoutMs=5000)=>executableDocumentStore(process.execPath,[script,file,mode],{timeoutMs})
 const python=()=>executableDocumentStore('/usr/bin/python3',[py,file,'normal'])
 let n=0,intercept=null
 const base=node(),wrapped={read:base.read,async commit(p,q){n++;if(intercept){const f=intercept;intercept=null;f()}return base.commit(p,q)}}
 s=await asyncDocumentSession(wrapped,{create:true});const owner=s.owner
 const first=await s.compare(plan),e=await s.evidence(first.id)
 assert.equal(first.winner,2);assert.deepEqual(state(),initial)
 assert.deepEqual(e.variants[1].draft,[{sku:'A',available:6,reserved:2},{sku:'B',available:4,reserved:1}])
 const mem=memorySession(initial);assert.equal((await mem.compare(plan)).pin,first.pin);mem.close()
 const j=journal(),count=n
 intercept=()=>peer.exec("UPDATE bins SET available=9 WHERE warehouse='west' AND sku='A'")
 await assert.rejects(s.compare(plan,{reuse:false}),/document changed/)
 assert.equal(n,count+1);assert.equal(journal(),j)
 await assert.rejects(s.approve(first.id,1,'stale'),/state changed|review changed|stale/)
 const live=state(),fresh=await s.compare(plan);assert.notEqual(fresh.pin,first.pin);s.close()
 const oldJournal=journal()
 s=await asyncDocumentSession(node('before'),{owner})
 await assert.rejects(s.approve(fresh.id,1,'before'),/outcome uncertain/)
 assert.deepEqual(state(),live);assert.equal(journal(),oldJournal)
 await assert.rejects(s.recover(fresh.id,'adopt','before'),/no matching/);s.close()
 // Real successful SQLite COMMIT then the callback itself throws.
 s=await asyncDocumentSession(node('after'),{owner})
 await assert.rejects(s.approve(fresh.id,1,'node-after'),/outcome uncertain/)
 const committed=state();assert.deepEqual(committed,{revision:1,inventory:[{sku:'A',available:7,reserved:2},{sku:'B',available:4,reserved:1}]})
 await assert.rejects(s.update(x=>{x.revision++}),/outcome uncertain/);s.close()
 // Original owner and key recovered through the existing Python producer,
 // against the same normalized SQLite state/journal, not a copied fixture.
 s=await asyncDocumentSession(python(),{owner})
 const receipt=await s.recover(fresh.id,'adopt','node-after')
 assert.equal(receipt.input.index,1);assert.deepEqual(receipt.state,committed)
 assert.deepEqual(receipt,JSON.parse(journal()).reviews.find(x=>x.id===fresh.id).adopt)
 await assert.rejects(s.recover(fresh.id,'adopt','wrong-key'),/no matching/)
 assert.deepEqual(state(),committed)
 const reversed=await s.undo(fresh.id,'py-reversal','node-after')
 assert.equal(reversed.parent,receipt.id);assert.deepEqual(state(),{...live,revision:2});s.close()
 s=await asyncDocumentSession(node(),{owner})
 assert.deepEqual(await s.recover(fresh.id,'undo','py-reversal'),reversed)
 const partial=await s.compare(plan);s.close()
 // Actual successful commit then prefix-only stdout and write error.
 s=await asyncDocumentSession(node('partial'),{owner})
 await assert.rejects(s.approve(partial.id,1,'partial'),/outcome uncertain/)
 const partialState=state();assert.equal(partialState.revision,3);s.close()
 s=await asyncDocumentSession(node(),{owner})
 const p=await s.recover(partial.id,'adopt','partial')
 assert.deepEqual(p.state,partialState);assert.deepEqual(state(),partialState)
 assert.equal(p.input.index,1);s.close()
 const savedJournal=journal()
 // Real malformed executable input produces no stdout success acknowledgement.
 const bad=spawnSync(process.execPath,[script,file,'normal'],{input:'{"op":"read","op":"commit","args":[]}\n',encoding:'utf8'})
 assert.notEqual(bad.status,0);assert.equal(bad.stdout,'');assert.equal(journal(),savedJournal);assert.deepEqual(state(),partialState)
 await assert.rejects(node('sleep',200).read(),/deadline/)
 // Actual bounded HTTP transport. The app owns request reads/caps/status/
 // authentication; the helper only handles the byte frame and callbacks.
 httpApp=openWarehouse(file)
 let drop=false,commits=0
 const app={read:()=>httpApp.read(),async commit(p,n){commits++;return httpApp.commit(p,n)}}
 server=createServer(async(req,res)=>{
  try{
   assert.equal(req.method,'POST');assert.equal(req.url,'/storage')
   const chunks=[];let size=0;for await(const chunk of req){size+=chunk.length;if(size>LIMIT){res.writeHead(413);return res.end()}chunks.push(chunk)}
   const response=await handleStorageFrame(Buffer.concat(chunks,size),app)
   if(drop&&response.equals(Buffer.from('{"result":true}\n')))return req.socket.destroy()
   res.writeHead(200,{'content-type':'application/x-ndjson'});res.end(response)
  }catch{if(!res.headersSent)res.writeHead(400);res.end()}
 })
 await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(0,'127.0.0.1',resolve)})
 const endpoint='http://127.0.0.1:'+server.address().port+'/storage',http=fetchDocumentStore(endpoint)
 s=await asyncDocumentSession(http,{owner})
 const h=await s.compare(plan);drop=true;const nc=commits
 await assert.rejects(s.approve(h.id,1,'http-original'),/outcome uncertain/);assert.equal(commits,nc+1)
 const httpState=state();assert.equal(httpState.revision,4);drop=false;s.close()
 s=await asyncDocumentSession(http,{owner})
 const resolved=await s.recover(h.id,'adopt','http-original')
 assert.deepEqual(resolved.state,httpState);assert.equal(commits,nc+1);assert.deepEqual(unrelated(),untouched)
 assert.deepEqual(resolved,JSON.parse(journal()).reviews.find(x=>x.id===h.id).adopt);s.close()
 console.log('Node producer: native separate process normalized SQLite + independent CAS/stale refusal; precommit callback rollback, postcommit callback throw, partial output write error, same-DB Python recovery/reversal; malformed executable/no ACK, caller deadline, actual bounded HTTP postcommit lost response and exact original-key recovery without redispatch PASS')
}finally{try{s?.close()}catch{};if(server){server.closeAllConnections();await new Promise(r=>server.close(r))}httpApp?.close();peer?.close();rmSync(dir,{recursive:true,force:true})}
