import assert from 'node:assert/strict'
import {DatabaseSync} from 'node:sqlite'
import {readFileSync} from 'node:fs'
import {sqliteTableProjectionStore} from '../sdk/janus_compose.mjs'
const F=n=>readFileSync(new URL('./view-projection-fixtures/view-'+n,import.meta.url),'utf8')
const config=()=>JSON.parse(F('config.json'))
const setup=()=>{const d=new DatabaseSync(':memory:');d.exec(F('schema.sql'));return d}
const d=setup(),st=sqliteTableProjectionStore(d,config())
const prior=await st.read()
const changed=structuredClone(prior.state);changed.revision++;changed.available[0].capacity=9
await assert.rejects(st.commit(prior,{state:changed,meta:{}}),/read-only field/)
assert.deepEqual(await st.read(),prior)
for(const [change,match] of [
 [c=>c.collections.available.writable=['capacity'],/read-only/],
 [c=>{c.collections.available.table=c.collections.available.view;delete c.collections.available.view},/ordinary main tables/],
 [c=>c.collections.available.table='bays',/invalid scoped collection/],
 [c=>c.revision={table:'available_bays',keyColumn:'id',key:'Bay-A',column:'capacity'},/ordinary main tables/],
 [c=>c.collections.available.view='missing',/main view/],
 [c=>c.collections.available.fields.push('unknown'),/invalid projection columns/],
]){let c=config();change(c);assert.throws(()=>sqliteTableProjectionStore(d,c),match)}
assert.deepEqual(await st.read(),prior)
const sql=d.prepare("SELECT sql FROM main.sqlite_schema WHERE name='available_bays'").get().sql
d.exec('DROP VIEW available_bays;'+sql+' WHERE 1=1')
await assert.rejects(st.read(),/view definition changed/)
await assert.rejects(st.commit(prior,{state:prior.state,meta:{}}),/view definition changed/)
d.exec('DROP VIEW available_bays;'+sql)
assert.deepEqual(await st.read(),prior)
d.exec("UPDATE bays SET capacity=4 WHERE workshop='north'")
assert.equal(await st.commit(prior,{state:prior.state,meta:{}}),false)
d.close()
const d2=setup();d2.exec('DROP VIEW available_bays;'+sql+' UNION ALL '+sql.slice(sql.indexOf('SELECT')))
await assert.rejects(sqliteTableProjectionStore(d2,config()).read(),/duplicate collection key/)
assert.equal(d2.prepare('SELECT count(*) n FROM janus_projection_journal').get().n,0);d2.close()
const d3=setup()
d3.exec("DROP VIEW available_bays;CREATE VIEW available_bays AS SELECT b.workshop,b.id,b.capacity-(SELECT count(*) FROM repairs r WHERE r.workshop=b.workshop AND r.bay=b.id) AS capacity,c.label AS cert FROM bays b JOIN certificates c ON c.id=b.certificate_id")
const dep=sqliteTableProjectionStore(d3,config()),p=await dep.read(),n=structuredClone(p.state);n.revision++;n.repairs[1].bay='Bay-A'
await assert.rejects(dep.commit(p,{state:n,meta:{}}),/exactly the requested state/)
assert.deepEqual(await dep.read(),p);d3.close()
console.log('Node actual readonly mutation, six invalid mapping controls, live DDL drift, same-revision CAS, duplicate key and dependent-view rollback PASS')
