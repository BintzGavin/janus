import assert from 'node:assert/strict'
import {DatabaseSync} from 'node:sqlite'
import {asyncDocumentSession,sqliteTableProjectionStore} from '../sdk/janus_compose.mjs'
const [file,mode,owner,id]=process.argv.slice(2)
const db=new DatabaseSync(file);db.exec('PRAGMA foreign_keys=ON;PRAGMA synchronous=FULL')
const cfg={resource:'rota-north',revision:{table:'teams',keyColumn:'id',key:'north',column:'rev'},collections:{
 shifts:{table:'shifts',scopeColumn:'team',scopeValue:'north',keyColumn:'id',fields:['id','minutes','worker'],writable:['worker']},
 reservations:{table:'reservations',scopeColumn:'team',scopeValue:'north',keyColumn:'id',fields:['id','minutes'],writable:['minutes']},
 staff:{table:'staff',scopeColumn:'team',scopeValue:'north',keyColumn:'id',fields:['id','capacity'],writable:[]}
},groups:{schedule:['shifts','reservations']}}
const score='export default s=>({covered:s.schedule.shifts.reduce((n,r)=>n+(r.worker===null?0:r.minutes),0),mismatch:s.schedule.reservations.reduce((n,r)=>n+Math.abs(r.minutes-s.schedule.shifts.filter(x=>x.worker===r.id).reduce((m,x)=>m+x.minutes,0)),0),overtime:s.schedule.reservations.reduce((n,r)=>n+Math.max(0,r.minutes-s.staff.find(x=>x.id===r.id).capacity),0)})'
const schedule=(a,b)=>({shifts:[{id:1,minutes:60,worker:a},{id:2,minutes:90,worker:b}],reservations:[{id:'A',minutes:(a==='A'?60:0)+(b==='A'?90:0)},{id:'B',minutes:(a==='B'?60:0)+(b==='B'?90:0)}]})
const plan={schema:'compose.json/1',write:'schedule',metric:'covered',order:'max',score,maximum:{mismatch:0,overtime:0},drafts:{cautious:schedule('A',null),balanced:schedule('A','B'),overbooked:schedule('A','A')}}
const st=sqliteTableProjectionStore(db,cfg)
if(mode==='snapshot'){console.log(JSON.stringify(await st.read()));db.close();process.exit(0)}
const c=await asyncDocumentSession(st,mode==='init'?{create:true}:{owner})
try{
 if(mode==='init'||mode==='review'){
  const h=await c.compare(plan);assert.deepEqual(h.quotes.map(q=>[q.covered,q.mismatch,q.overtime,q.eligible]),[[0,0,0,false],[60,0,0,true],[150,0,0,true],[150,0,50,false]]);assert.equal(h.winner,2)
  console.log(JSON.stringify({owner:c.owner,id:h.id,quotes:h.quotes}))
 }else if(mode==='recover'){
  const a=await c.recover(id,'adopt','lost')
  assert.deepEqual(a.state.schedule,schedule('A',null))
  const u=await c.undo(id,'reverse','lost');assert.equal(u.parent,a.id);assert.deepEqual(u.state.schedule,schedule(null,null))
  console.log(JSON.stringify({adopt:a,undo:u}))
 }else if(mode==='stale'){
  await assert.rejects(c.approve(id,1,'stale'),/changed/);console.log(JSON.stringify({stale:true}))
 }else if(mode==='controls'){
  const b=await st.read()
  for(const groups of [null,{}, {schedule:['shifts']},{schedule:['shifts','unknown']},{schedule:['shifts','shifts']},{staff:['shifts','reservations']},{schedule:['shifts','reservations'],overlap:['shifts','staff']}]){
   assert.throws(()=>sqliteTableProjectionStore(db,{...cfg,groups}),/invalid projection group/)
  }
  const reversed=sqliteTableProjectionStore(db,{...cfg,groups:{schedule:['reservations','shifts']}})
  assert.deepEqual(await reversed.read(),b)
  const flat=sqliteTableProjectionStore(db,{...cfg,groups:undefined});await assert.rejects(flat.read(),/mapping identity/)
  for(const mutate of [n=>delete n.schedule.reservations,n=>n.schedule.other=[],n=>n.schedule.shifts[0].minutes=75,n=>{n.schedule.shifts[0].worker='A';n.schedule.reservations[0].minutes=-1}]){
   const n=structuredClone(b.state);n.revision++;mutate(n)
   await assert.rejects(st.commit(b,{state:n,meta:b.meta}));assert.deepEqual(await st.read(),b)
  }
  console.log(JSON.stringify({controls:true}))
 }else throw Error('unknown mode')
}finally{c.close();db.close()}
