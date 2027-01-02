import assert from 'node:assert/strict'
import {DatabaseSync} from 'node:sqlite'
import {asyncDocumentSession,sqliteTableProjectionStore} from '../sdk/janus_compose.mjs'
const [file,mode,owner,id]=process.argv.slice(2)
const db=new DatabaseSync(file);db.exec('PRAGMA foreign_keys=ON;PRAGMA synchronous=FULL')
const col=scopeValue=>({table:'inventory',scopeColumn:'site',scopeValue,keyColumn:'sku',fields:['sku','qty','kind'],writable:['qty']})
const cfg={resource:'transfer',revision:{table:'revisions',keyColumn:'id',key:'transfer',column:'rev'},collections:{west:col('west'),east:col('east')},groups:{transfer:['west','east']},partitionedTables:['inventory']}
const st=sqliteTableProjectionStore(db,cfg)
if(mode==='snapshot'){console.log(JSON.stringify(await st.read()));db.close();process.exit(0)}
const c=await asyncDocumentSession(st,mode==='init'?{create:true}:{owner})
const stock=(a,b)=>({west:[{sku:'A',qty:a,kind:'stock'}],east:[{sku:'A',qty:b,kind:'stock'}]})
const score='export default s=>({imbalance:Math.abs(s.transfer.west[0].qty-s.transfer.east[0].qty),invalid:Number(s.transfer.west[0].qty<0||s.transfer.east[0].qty<0||s.transfer.west[0].qty+s.transfer.east[0].qty!==25)})'
const plan={schema:'compose.json/1',write:'transfer',metric:'imbalance',order:'min',score,maximum:{invalid:0},drafts:{safe:stock(13,12),bad:stock(-1,26)}}
try{
 if(mode==='init'||mode==='review'){const h=await c.compare(plan);assert.equal(h.winner,1);assert.deepEqual(h.quotes.map(x=>x.eligible),[false,true,false]);console.log(JSON.stringify({owner:c.owner,id:h.id}))}
 else if(mode==='recover'){const a=await c.recover(id,'adopt','lost');assert.deepEqual(a.state.transfer,stock(13,12));const u=await c.undo(id,'reverse','lost');assert.equal(u.parent,a.id);assert.deepEqual(u.state.transfer,stock(20,5));console.log(JSON.stringify({adopt:a,undo:u}))}
 else if(mode==='stale'){await assert.rejects(c.approve(id,1,'stale'),/changed/);console.log(JSON.stringify({stale:true}))}
 else throw Error('unknown mode')
}finally{c.close();db.close()}

