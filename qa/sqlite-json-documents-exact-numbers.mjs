import assert from 'node:assert/strict'
import {DatabaseSync} from 'node:sqlite'
import {sqliteJSONDocumentProjectionStore as adapter} from '../sdk/janus_sqlite_json_documents.mjs'
const oldMode=process.argv.includes('--expect-vulnerable')
const setup=body=>{
 const db=new DatabaseSync(':memory:')
 db.exec('PRAGMA foreign_keys=ON;CREATE TABLE janus_projection_journal(resource TEXT PRIMARY KEY,body TEXT NOT NULL) STRICT;CREATE TABLE items(id INTEGER PRIMARY KEY,rev INTEGER NOT NULL,config TEXT NOT NULL,extra TEXT NOT NULL,label TEXT NOT NULL) STRICT')
 const extra='{ "keep": [1.0, 100e-2], "text":"-1e-324" }'
 db.prepare('INSERT INTO items VALUES(1,0,?,?,?)').run(body,extra,'unmapped')
 const m=column=>({table:'items',keys:{id:1},column})
 const config={resource:'r',group:'docs',revision:m('rev'),documents:{config:m('config'),extra:m('extra')}}
 return {db,a:adapter(db,config),extra}
}
if(oldMode){
 const {db,a}=setup('{"ratio":1e-324,"units":4}')
 const s=await a.read();assert.equal(s.state.docs.config.ratio,0)
 assert(await a.commit(s,{state:s.state,meta:{owner:'test'}}))
 let current=await a.read(),next=structuredClone(current.state);next.revision++;next.docs.config.units=5
 assert(await a.commit(current,{state:next,meta:current.meta}))
 assert.equal(JSON.parse(db.prepare('SELECT config FROM items').get().config).ratio,0)
 assert.equal(db.prepare('SELECT config FROM items').get().config.includes('1e-324'),false)
 db.close();console.log('original silent mathematical fraction loss reproduced');process.exit(0)
}
const invalid=['1e-324','1e-10000','-1e-324','1.0000000000000001','9007199254740991.4','9007199254740990.5','0.999999999999999999999','-0','-0.0','-0e100','9007199254740992','1e10000','1e-'+'9'.repeat(4096),'1e+'+'9'.repeat(4096)]
for(const token of invalid){
 const body='{"units":4,"nested":[{"ratio":'+token+'}]}'
 const {db,a,extra}=setup(body)
 await assert.rejects(a.read())
 assert.deepEqual(Object.values(db.prepare('SELECT rev,config,extra,label FROM items').get()),[0,body,extra,'unmapped'])
 assert.equal(db.prepare('SELECT count(*) AS n FROM janus_projection_journal').get().n,0)
 assert.equal(db.isTransaction,false);db.close()
}
const legal=['0','0.0','0e-10000','0e+'+'9'.repeat(4096),'1.0','100e-2','0.01e2','-2.00','9007199254740991000e-3','9007199254740991.000000000000000000000','-9007199254740991.0','1e+0000000000000000000000000','1000'+'0'.repeat(4096)+'e-4096']
const body='{ "units":4,"samples":['+legal.join(',')+'], "escaped":"\\\"1e-324", "nested":{"ratio":"1e-324"} }'
const {db,a,extra}=setup(body)
let s=await a.read();assert.deepEqual(s.state.docs.config.samples,legal.map(Number));assert(await a.commit(s,{state:s.state,meta:{owner:'test'}}))
assert.deepEqual(Object.values(db.prepare('SELECT rev,config,extra,label FROM items').get()),[0,body,extra,'unmapped'])
s=await a.read();let next=structuredClone(s.state);next.revision++;next.docs.config.units=5
assert(await a.commit(s,{state:next,meta:s.meta}))
const now=await a.read();assert.deepEqual(now.state.docs.config.samples,legal.map(Number));assert.equal(now.state.docs.config.units,5)
assert.equal(db.prepare('SELECT extra FROM items').get().extra,extra)
db.prepare('UPDATE items SET extra=?').run('{"ratio":1e-324}')
await assert.rejects(a.read())
assert.equal(db.prepare('SELECT extra FROM items').get().extra,'{"ratio":1e-324}')
assert.equal(db.isTransaction,false);db.close()
console.log('exact mathematical integer storage: '+invalid.length+' invalid pre-enrollment, '+legal.length+' valid encodings, metadata raw preservation, unchanged column raw preservation, enrolled invalid read refused PASS')
