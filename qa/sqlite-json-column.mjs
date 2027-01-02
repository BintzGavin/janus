import assert from 'node:assert/strict'
import {DatabaseSync} from 'node:sqlite'
import {createHash} from 'node:crypto'
import {mkdtempSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join,resolve,dirname} from 'node:path'
import {fileURLToPath,pathToFileURL} from 'node:url'
import {cases} from './sqlite-json-column-fixtures.mjs'
const sdk=resolve(process.argv[2]||join(dirname(fileURLToPath(import.meta.url)),'../sdk'))
const {asyncDocumentSession,sqliteJSONColumnStore}=await import(pathToFileURL(join(sdk,'janus_compose.mjs')))
const dir=mkdtempSync(join(tmpdir(),'janus-json-column-'))
const frozen={project:'eed31087735c230e0d1194f1bc1e6d185f39f2aea132c04e4598a1bc1fe311f1',facility:'734514e08a481cb2b762981733fc9779ce21530c948094b5c60c8312ec8e9efa'}
const ident=s=>'"'+s+'"'
const digest=x=>createHash('sha256').update(JSON.stringify(x)).digest('hex')
try{
 for(const x of cases){
  assert.equal(digest({initial:x.initial,chosen:{...x.initial,revision:1,work:x.chosen}}),frozen[x.name])
  const file=join(dir,x.name+'.db'),db=new DatabaseSync(file),peer=new DatabaseSync(file)
  db.exec(x.schema+'CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY NOT NULL,body TEXT NOT NULL) STRICT, WITHOUT ROWID;CREATE TABLE audit(v TEXT);INSERT INTO audit VALUES(\'keep\')')
  const cols=Object.keys(x.keys),where=cols.map(k=>ident(k)+'=?').join(' AND '),vals=Object.values(x.keys),otherVals=cols.map(k=>x.other[k])
  const pretty=JSON.stringify(x.initial,null,2)+'\n',resource=x.name+'-west'
  const insert=db.prepare('INSERT INTO '+ident(x.table)+'('+[...cols,x.column,'title'].map(ident).join(',')+') VALUES(?,?,?,?)')
  insert.run(...vals,pretty,x.context);insert.run(...otherVals,pretty,'other tenant')
  const read=peer.prepare('SELECT '+ident(x.column)+' AS body,title FROM '+ident(x.table)+' WHERE '+where)
  const alter=peer.prepare('UPDATE '+ident(x.table)+' SET '+ident(x.column)+'=? WHERE '+where)
  const current=()=>read.get(...vals),other=()=>read.get(...otherVals),journal=()=>peer.prepare('SELECT body FROM janus_projection_journal WHERE resource=?').get(resource)?.body
  const opts={resource,table:x.table,column:x.column,keys:x.keys}
  const base=sqliteJSONColumnStore(db,opts),wrong=sqliteJSONColumnStore(db,{...opts,keys:x.other})
  const unbound=await base.read(),wrongPrior=await wrong.read()
  assert.notEqual(unbound.mappingFingerprint,wrongPrior.mappingFingerprint)
  assert.deepEqual(unbound.state,wrongPrior.state)
  await assert.rejects(wrong.commit(unbound,{state:unbound.state,meta:{}}),/mapping identity mismatch/)
  assert.equal(journal(),undefined)
  let drift=false,lose=false
  const storage={read:base.read,async commit(p,n){
    if(drift){drift=false;alter.run(JSON.stringify(JSON.parse(current().body))+' ',...vals)}
    const result=await base.commit(p,n)
    if(result&&lose){lose=false;throw Error('actual commit acknowledgement lost')}
    return result
  }}
  let s=await asyncDocumentSession(storage,{create:true})
  try{
   const owner=s.owner,revKeys=Object.fromEntries([...Object.entries(x.keys)].reverse())
   assert.equal((await sqliteJSONColumnStore(db,{...opts,keys:revKeys}).read()).mappingFingerprint,unbound.mappingFingerprint)
   await assert.rejects(wrong.read(),/mapping identity mismatch/)
   assert.equal(current().body,pretty)
   const plan={schema:'compose.json/1',write:'work',metric:'value',order:'max',score:x.score,drafts:{chosen:x.chosen,invalid:x.invalid}}
   const r=await s.compare(plan);assert.equal(current().body,pretty)
   const oldJournal=journal()
   drift=true;await assert.rejects(s.compare(plan,{reuse:false}),/document changed/)
   assert.equal(journal(),oldJournal);assert.equal(current().body,JSON.stringify(x.initial)+' ')
   // Exact text CAS refusal independent of meaningful logical state.
   const direct=await base.read();alter.run(pretty,...vals)
   assert.equal(await base.commit(direct,{state:direct.state,meta:direct.meta}),false)
   const reviewed=await s.compare(plan),beforeBad=journal()
   await assert.rejects(s.approve(reviewed.id,2,'violates-existing-check'),/outcome uncertain/)
   assert.equal(journal(),beforeBad);assert.equal(current().body,pretty)
   s.close();s=await asyncDocumentSession(storage,{owner})
   await assert.rejects(s.recover(reviewed.id,'adopt','violates-existing-check'),/no matching/)
   const fresh=await s.compare(plan)
   lose=true;await assert.rejects(s.approve(fresh.id,1,'chosen'),/outcome uncertain/)
   s.close();s=await asyncDocumentSession(sqliteJSONColumnStore(db,{...opts,keys:revKeys}),{owner})
   const a=await s.recover(fresh.id,'adopt','chosen')
   assert.deepEqual(a.state,{...x.initial,work:x.chosen,revision:1})
   assert.deepEqual(JSON.parse(current().body),a.state);assert(!Object.hasOwn(JSON.parse(current().body),'_janus'))
   const u=await s.undo(fresh.id,'reverse','chosen')
   assert.equal(u.parent,a.id);assert.deepEqual(u.state,{...x.initial,revision:2})
   assert.deepEqual(await s.recover(fresh.id,'undo','reverse'),u)
   assert.equal(current().title,x.context);assert.equal(other().body,pretty);assert.equal(other().title,'other tenant')
   assert.equal(peer.prepare('SELECT v FROM audit').get().v,'keep')
   if(x.name==='project'){
     const affinity=sqliteJSONColumnStore(db,{...opts,resource:'type-mismatch',keys:{...x.keys,project_id:'7'}})
     await assert.rejects(affinity.read(),/typed JSON column row/)
   }
   // Same-revision duplicate-key JSON is valid SQLite JSON, not valid adapter data.
   const final=current().body
   alter.run(final.slice(0,-1)+',"revision":2}',...vals)
   await assert.rejects(base.read(),/duplicate storage JSON key/)
   alter.run(final,...vals)
   peer.exec('CREATE TRIGGER block_source AFTER UPDATE ON '+ident(x.table)+" BEGIN INSERT INTO audit VALUES('bad'); END")
   await assert.rejects(base.read(),/no triggers/)
   assert.equal(peer.prepare('SELECT count(*) AS n FROM audit').get().n,1)
  }finally{s?.close();peer.close();db.close()}
  console.log(x.name+': existing composite-key JSON, exact text CAS, mapping isolation, CHECK rollback, lost ACK/recovery/reversal PASS')
 }
}finally{rmSync(dir,{recursive:true,force:true})}
// Independently reproduced INTEGER/REAL SQLite storage-class drift.
{
 const db=new DatabaseSync(':memory:')
 db.exec("CREATE TABLE typed(k ANY PRIMARY KEY,body TEXT) STRICT; INSERT INTO typed VALUES(7,'{\"revision\":0}'); CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY NOT NULL,body TEXT NOT NULL) STRICT, WITHOUT ROWID")
 const store=sqliteJSONColumnStore(db,{resource:'typed',table:'typed',keys:{k:7},column:'body'})
 const prior=await store.read()
 db.exec("UPDATE typed SET k=7.0")
 await assert.rejects(store.commit(prior,{state:{revision:1},meta:{owner:'x'}}),/typed JSON column row/)
 assert.equal(db.prepare('SELECT typeof(k) t,body FROM typed').get().t,'real')
 assert.equal(db.prepare('SELECT body FROM typed').get().body,'{"revision":0}')
 assert.equal(db.prepare('SELECT count(*) n FROM janus_projection_journal').get().n,0)
 db.exec("CREATE TABLE real_key(k REAL PRIMARY KEY,body TEXT); INSERT INTO real_key VALUES(7,'{\"revision\":0}')")
 const wrong=sqliteJSONColumnStore(db,{resource:'real',table:'real_key',keys:{k:7},column:'body'})
 await assert.rejects(wrong.read(),/typed JSON column row/)
 db.close(); console.log('exact SQLite storage types and INTEGER→REAL mutation fail closed PASS')
}
// A valid schema may have foreign-key cascades; never let a projection mutate another row.
{
 const db=new DatabaseSync(':memory:')
 db.exec("PRAGMA foreign_keys=ON; CREATE TABLE f(k INTEGER PRIMARY KEY,body TEXT UNIQUE); INSERT INTO f VALUES(7,'{\"revision\":0}'); CREATE TABLE child(body TEXT REFERENCES f(body) ON UPDATE CASCADE); INSERT INTO child VALUES('{\"revision\":0}'); CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY NOT NULL,body TEXT NOT NULL) STRICT, WITHOUT ROWID;")
 const store=sqliteJSONColumnStore(db,{resource:'cascade',table:'f',keys:{k:7},column:'body'}),prior=await store.read()
 await assert.rejects(store.commit(prior,{state:{revision:1},meta:{owner:'x'}}),/unexpected rows/)
 assert.equal(db.prepare('SELECT body FROM f').get().body,'{"revision":0}')
 assert.equal(db.prepare('SELECT body FROM child').get().body,'{"revision":0}')
 assert.equal(db.prepare('SELECT count(*) n FROM janus_projection_journal').get().n,0)
 db.exec("CREATE TEMP TRIGGER temp_drift AFTER UPDATE ON main.f BEGIN SELECT 1; END")
 await assert.rejects(store.read(),/no triggers/)
 db.close(); console.log('foreign-key cascade rolls back business and journal; temp trigger refused PASS')
}
