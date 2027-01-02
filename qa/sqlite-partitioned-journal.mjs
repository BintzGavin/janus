import {DatabaseSync} from 'node:sqlite'
import assert from 'node:assert/strict'
import {sqliteTableProjectionStore as Adapter} from '../sdk/janus_sqlite_table_projection.mjs'
for(const [col,second] of [['NOCASE','warehouse'],['RTRIM','Warehouse '],['BINARY','warehouse']])for(const changed of [false,true]){
 const d=new DatabaseSync(':memory:')
 d.exec(`PRAGMA foreign_keys=ON;CREATE TABLE revisions(id TEXT PRIMARY KEY,rev INTEGER) STRICT;INSERT INTO revisions VALUES('r',0);CREATE TABLE janus_projection_journal(resource TEXT COLLATE ${col} PRIMARY KEY ON CONFLICT REPLACE,body TEXT NOT NULL) STRICT;CREATE TABLE units(scope TEXT NOT NULL,sku TEXT NOT NULL,qty INTEGER NOT NULL,PRIMARY KEY(scope,sku)) STRICT,WITHOUT ROWID;INSERT INTO units VALUES('West','A',5),('East','A',6),('other','A',7)`)
 const c=s=>({table:'units',scopeColumn:'scope',scopeValue:s,keyColumn:'sku',fields:['sku','qty'],writable:['qty']})
 const opt=resource=>({resource,revision:{table:'revisions',keyColumn:'id',key:'r',column:'rev'},collections:{a:c('West'),b:c('East')},groups:{move:['a','b']},partitionedTables:['units']})
 const x=Adapter(d,opt('Warehouse')),xs=await x.read()
 assert(await x.commit(xs,{state:xs.state,meta:{owner:'owner-one'}}))
 const before=await x.read(),rows=d.prepare('SELECT resource,body FROM janus_projection_journal ORDER BY resource COLLATE BINARY').all(),y=Adapter(d,opt(second)),ys=await y.read()
 assert.equal(ys.journal,null)
 let n=structuredClone(ys.state);if(changed){n.revision++;n.move.a[0].qty=8}
 if(col!=='BINARY'){
  await assert.rejects(y.commit(ys,{state:n,meta:{owner:'owner-two'}}))
  assert.deepEqual(await x.read(),before)
  assert.deepEqual(d.prepare('SELECT resource,body FROM janus_projection_journal ORDER BY resource COLLATE BINARY').all(),rows)
  assert.equal(d.prepare("SELECT qty FROM units WHERE scope='West'").get().qty,5)
  assert.equal(d.prepare('SELECT rev FROM revisions').get().rev,0)
  assert.equal((await y.read()).journal,null)
 }else{
  assert(await y.commit(ys,{state:n,meta:{owner:'owner-two'}}))
  assert.equal((await y.read()).meta.owner,'owner-two')
  assert.equal((await x.read()).journal,before.journal)
 }
 assert.equal(d.prepare("SELECT qty FROM units WHERE scope='other'").get().qty,7)
 assert.equal(d.isTransaction,false);d.close()
 console.log(col,changed?'app+meta':'meta-only','PASS')
}
