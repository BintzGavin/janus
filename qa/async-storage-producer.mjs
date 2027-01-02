import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {createInterface} from 'node:readline';
import {once} from 'node:events';
import {asyncDocumentSession} from '../sdk/janus_compose.mjs';
import {storageRequest,storageReply,storageTransport} from '../sdk/janus_storage_wire.mjs';
const child=spawn('python3',['-B','qa/async-storage-producer.py'],{stdio:['pipe','pipe','inherit']});
const lines=createInterface({input:child.stdout,crlfDelay:Infinity})[Symbol.asyncIterator]();
let sent=0;
async function line(frame){
  sent++;child.stdin.write(frame);
  const {value,done}=await lines.next();if(done)throw Error('owner closed');
  if(value==='!lost')throw Error('test transport lost acknowledgement after commit');
  return value;
}
const storage=storageTransport(async request=>storageReply(Buffer.from(await line(storageRequest(request))+'\n')));
try{
 let c=await asyncDocumentSession(storage,{create:true});const owner=c.owner;
 const plan={schema:'compose.json/1',write:'slots',metric:'filled',order:'max',maximum:{overflow:0},score:'export default s=>({filled:s.slots.reduce((a,b)=>a+b,0),overflow:Math.max(0,s.slots.reduce((a,b)=>a+b,0)-s.limit)})',drafts:{steady:[3,4],best:[5,5],bad:[9,9]}};
 const h=await c.compare(plan);assert.equal(h.winner,2);assert.deepEqual(h.quotes.map(q=>q.filled),[6,7,10,18]);
 await assert.rejects(c.approve(h.id,1,'approval'),/uncertain/);
 const before=sent;await assert.rejects(c.update(()=>{}),/uncertain/);assert.equal(sent,before);c.close();
 c=await asyncDocumentSession(storage,{owner});const a=await c.recover(h.id,'adopt','approval');assert.equal(a.state.revision,4);assert.deepEqual(a.state.slots,[3,4]);assert.deepEqual(a.state.audit,{tags:['original']});assert.equal(a.state.nullable,null);
 const u=await c.undo(h.id,'reverse','approval');assert.equal(u.parent,a.id);assert.equal(u.state.revision,5);assert.deepEqual(u.state.slots,[2,4]);assert.deepEqual(await c.recover(h.id,'undo','reverse'),u);c.close();
 const p=await storage.read(),q=await storage.read();q.state.audit.tags.push('external');assert.equal(await storage.commit(q,{state:q.state,meta:q.meta}),true);assert.equal(await storage.commit(p,{state:p.state,meta:p.meta}),false);
 const stats=JSON.parse(await line(Buffer.from('!stats\n')));assert.equal(stats.lost,true);assert.deepEqual(stats.state.audit.tags,['original','external']);assert.equal(stats.state.revision,5);
 console.log(JSON.stringify({proof:'native Node Compose + real Python async framed SQLite CAS',scores:h.quotes.map(q=>q.filled),winner:h.winner,explicit:1,confirmedRevision:a.state.revision,reversedRevision:u.state.revision,sent,stats}));
}finally{child.stdin.end();await once(child,'exit')}
