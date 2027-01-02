import assert from 'node:assert/strict'
import {DatabaseSync} from 'node:sqlite'
import {sqliteJSONDocumentProjectionStore as adapter} from '../sdk/janus_sqlite_json_documents.mjs'
import {evaluate,project,apply,digest} from '../sdk/compose_engine.mjs'
import {readFileSync} from 'node:fs'
const engine=digest(readFileSync(new URL('../sdk/compose_engine.mjs',import.meta.url),'utf8'))
const mapping=(table,keys,column)=>({table,keys,column})
function fixture(kind){
 const db=new DatabaseSync(':memory:')
 db.exec('PRAGMA foreign_keys=ON;CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT;')
 if(kind==='service'){
  db.exec("CREATE TABLE service_revisions(tenant TEXT,service INTEGER,rev INTEGER NOT NULL,PRIMARY KEY(tenant,service)) STRICT;INSERT INTO service_revisions VALUES('north',7,0);CREATE TABLE service_configs(tenant TEXT,service INTEGER,routing TEXT NOT NULL CHECK(json_valid(routing) AND json_extract(routing,'$.capacity')>=0),rules TEXT NOT NULL CHECK(json_valid(rules)),memo TEXT,PRIMARY KEY(tenant,service)) STRICT;CREATE TABLE limits(tenant TEXT,service INTEGER,policy TEXT NOT NULL CHECK(json_valid(policy) AND json_extract(policy,'$.max')>=0),memo TEXT,PRIMARY KEY(tenant,service)) STRICT")
  let q=db.prepare('INSERT INTO service_configs VALUES(?,?,?,?,?)')
  q.run('north',7,'{ "capacity": 8, "zones":["a","b"] }','{ "allow": ["a"] }','keep service');q.run('south',7,'{"capacity":3,"zones":["z"]}','{"allow":["z"]}','other')
  q=db.prepare('INSERT INTO limits VALUES(?,?,?,?)');q.run('north',7,'{ "max": 10 }','keep limit');q.run('south',7,'{"max":5}','other')
  const keys={tenant:'north',service:7},config={resource:'service-7',group:'change',revision:mapping('service_revisions',keys,'rev'),documents:{routing:mapping('service_configs',keys,'routing'),rules:mapping('service_configs',keys,'rules'),limit:mapping('limits',keys,'policy')}}
  return {db,config,readRows:()=>[db.prepare('SELECT * FROM service_configs ORDER BY tenant').all(),db.prepare('SELECT * FROM limits ORDER BY tenant').all(),db.prepare('SELECT * FROM service_revisions ORDER BY tenant').all()],
   score:'export default s=>({headroom:s.change.limit.max-s.change.routing.capacity,invalid:Number(s.change.limit.max<s.change.routing.capacity)})',
   program:'export default s=>({...s.change,routing:{...s.change.routing,capacity:4},limit:{max:12}})',
   checkAdopt:s=>assert.deepEqual(s.change,{limit:{max:12},routing:{capacity:4,zones:['a','b']},rules:{allow:['a']}}),
   untouched:()=>[db.prepare("SELECT rules,memo FROM service_configs WHERE tenant='north'").get(),db.prepare("SELECT * FROM service_configs WHERE tenant='south'").get(),db.prepare("SELECT * FROM limits WHERE tenant='south'").get()],
   drift:()=>db.exec("UPDATE service_configs SET rules='{ \"allow\": [ \"a\" ] }' WHERE tenant='north' AND service=7"),
   invalid:s=>{s.change.limit.max=18;s.change.routing.capacity=-1},
   rollbackCheck:()=>db.prepare('SELECT count(*) AS n FROM janus_projection_journal').get().n
  }
 }
 db.exec("CREATE TABLE planning(warehouse TEXT,week INTEGER,rev INTEGER NOT NULL,allocation TEXT NOT NULL CHECK(json_valid(allocation)),reserve TEXT NOT NULL CHECK(json_valid(reserve) AND json_extract(reserve,'$.units')>=0),label TEXT,CHECK(json_extract(allocation,'$.slots[0]')+json_extract(allocation,'$.slots[1]')=json_extract(reserve,'$.units')),PRIMARY KEY(warehouse,week)) STRICT")
 let q=db.prepare('INSERT INTO planning VALUES(?,?,?,?,?,?)')
 q.run('west',9,0,'{ "slots": [2,4] }','{ "units": 6 }','retain')
 q.run('east',9,13,'{ "slots":[1,3] }','{"units":4}','unrelated')
 const config={resource:'planning-9',group:'change',revision:mapping('planning',{warehouse:'west',week:9},'rev'),documents:{allocation:mapping('planning',{warehouse:'west',week:9},'allocation'),reserve:mapping('planning',{warehouse:'west',week:9},'reserve')}}
 return {db,config,readRows:()=>db.prepare('SELECT * FROM planning ORDER BY warehouse').all(),
  score:'export default s=>({balance:s.change.reserve.units,invalid:Number(s.change.reserve.units<0||s.change.reserve.units!==s.change.allocation.slots.reduce((a,b)=>a+b,0))})',
  program:'export default s=>({allocation:{slots:[1,2]},reserve:{units:3}})',
  checkAdopt:s=>assert.deepEqual(s.change,{allocation:{slots:[1,2]},reserve:{units:3}}),
  untouched:()=>[db.prepare("SELECT label FROM planning WHERE warehouse='west'").get(),db.prepare("SELECT * FROM planning WHERE warehouse='east'").get()],
  drift:()=>db.exec("UPDATE planning SET reserve='{ \"units\" : 6 }' WHERE warehouse='west' AND week=9"),
  invalid:s=>{s.change.allocation.slots=[1];s.change.reserve.units=-1}
 }
}
for(const kind of ['service','planning']){
 const {db,config,readRows,score,program,checkAdopt,untouched,drift,invalid}=fixture(kind),a=adapter(db,config)
 const original=readRows(),snap=await a.read(),u=untouched()
 assert.equal(snap.journal,null);assert.equal(snap.state.revision,0)
 assert.equal(Object.getOwnPropertyDescriptor(snap,'mappingFingerprint').writable,false)
 const ordered=structuredClone(config);ordered.documents=Object.fromEntries(Object.entries(ordered.documents).reverse())
 assert.equal((await adapter(db,ordered).read()).mappingFingerprint,snap.mappingFingerprint)
 const mismatched=structuredClone(config);mismatched.group='different'
 await assert.rejects(adapter(db,mismatched).commit(snap,{state:snap.state,meta:{owner:'test'}}),/mapping identity/)
 const duplicate=structuredClone(config),names=Object.keys(config.documents);duplicate.documents[names[1]]=duplicate.documents[names[0]]
 assert.throws(()=>adapter(db,duplicate),/duplicate JSON document target/)
 assert(await a.commit(snap,{state:snap.state,meta:{owner:'test'}}))
 assert.deepEqual(readRows(),original)
 let initial=await a.read()
 const before=readRows(),spec={engine,node:process.version,schema:'compose.json/1',write:'change',metric:kind==='service'?'headroom':'balance',order:kind==='service'?'max':'min',maximum:{invalid:0},names:['change'],base:initial.state,score,programs:{change:program},routes:[['change']]}
 const review=await evaluate(spec),selected=project(review.bundle,1);checkAdopt(selected)
 assert(await a.commit(initial,{state:selected,meta:initial.meta}))
 const adopted=await a.read();assert.deepEqual(adopted.state,selected);assert.deepEqual(untouched(),u)
 const reversed=structuredClone(adopted.state);apply(reversed,review.bundle,1,true)
 assert(await a.commit(adopted,{state:reversed,meta:adopted.meta}))
 const undo=await a.read();assert.equal(undo.state.revision,2);assert.deepEqual(undo.state.change,initial.state.change);assert.deepEqual(untouched(),u)
 let stale=await a.read(),next=structuredClone(stale.state);next.revision++
 drift();const drifted=readRows();assert.deepEqual((await a.read()).state,stale.state);assert.equal(await a.commit(stale,{state:next,meta:stale.meta}),false);assert.deepEqual(readRows(),drifted)
 let current=await a.read();next=structuredClone(current.state);next.revision++;invalid(next)
 const old=readRows(),prior=await a.read();await assert.rejects(a.commit(current,{state:next,meta:current.meta}));assert.deepEqual(readRows(),old);assert.deepEqual(await a.read(),prior);assert.equal(db.isTransaction,false)
 const bad=structuredClone(config);bad.documents[names[0]].keys=Object.fromEntries(Object.entries(bad.documents[names[0]].keys).map(([k,v])=>[k,typeof v==='number'?String(v):v]))
 await assert.rejects(async()=>adapter(db,bad).read(),/typed JSON document row/)
 const table=config.documents[names[0]].table;db.exec('CREATE TEMP TRIGGER side AFTER UPDATE ON '+table+' BEGIN SELECT 1; END')
 await assert.rejects(a.read(),/no triggers/);db.exec('DROP TRIGGER side');assert.deepEqual(await a.read(),prior)
 console.log(kind,'native exact mapping, compare/adopt/undo, raw stale, atomic constraint rollback, untouched rows/fields, typed key, duplicate target and late trigger PASS',prior.mappingFingerprint)
 db.close()
}
