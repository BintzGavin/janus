// Declarative fixed-membership normalized SQLite projection.
// Applications own schema, resource scope, and complete behavior-relevant fields.
import {createHash} from 'node:crypto'
import {sqliteProjectionStore} from './janus_sqlite_projection.mjs'
import {check,record,num,raw} from './jh1.mjs'
const name=s=>typeof s==='string'&&/^[A-Za-z][A-Za-z0-9_]{0,63}$/.test(s)
const quote=s=>'"'+s+'"'
const scalar=v=>v===null||Number.isSafeInteger(v)||typeof v==='string'&&v.isWellFormed()
const key=v=>Number.isSafeInteger(v)||typeof v==='string'&&v.length>0&&v.isWellFormed()&&!v.includes('\0')
const exact=(o,ks)=>record(o)&&Object.keys(o).length===ks.length&&ks.every(k=>Object.hasOwn(o,k))
const unique=a=>new Set(a).size===a.length
const one=n=>n===1||n===1n
const MAX_COLLECTIONS=8,MAX_FIELDS=32,MAX_ROWS=10000
export function sqliteTableProjectionStore(db,{resource,revision,collections}={}){
 check(db?.isTransaction===false,'use an idle application SQLite connection')
 check(exact(revision,['table','keyColumn','key','column'])&&name(revision.table)&&name(revision.keyColumn)&&name(revision.column)&&revision.keyColumn!==revision.column&&key(revision.key),'invalid revision row mapping')
 check(record(collections),'invalid collection mappings')
 const entries=Object.entries(collections)
 check(entries.length>=1&&entries.length<=MAX_COLLECTIONS&&entries.every(([n])=>name(n)&&!['revision','constructor','prototype'].includes(n)),'invalid projection collection names')
 const tables=new Map(db.prepare("SELECT name,type FROM pragma_table_list WHERE schema='main'").all().map(r=>[r.name,r.type]))
 const used=new Set()
 let viewSQL
 function viewDefinition(view){
  viewSQL??=db.prepare("SELECT sql FROM main.sqlite_schema WHERE type='view' AND name COLLATE BINARY = ? LIMIT 2")
  const rows=viewSQL.all(view)
  check(rows.length===1&&typeof rows[0].sql==='string'&&rows[0].sql.isWellFormed(),'invalid main view definition')
  return createHash('sha256').update(rows[0].sql).digest('hex')
 }
 function fields(table,cols,kind='table'){
  check(name(table)&&!/^sqlite_/i.test(table)&&table.toLowerCase()!=='janus_projection_journal'&&tables.get(table)===kind&&!used.has(table.toLowerCase()),kind==='view'?'expected distinct main view':'expected distinct ordinary main tables')
  used.add(table.toLowerCase())
  const actual=new Set(db.prepare('PRAGMA main.table_xinfo('+quote(table)+')').all().filter(r=>r.hidden===0||r.hidden===0n).map(r=>r.name))
  check(cols.every(c=>name(c)&&actual.has(c))&&unique(cols),'invalid projection columns')
 }
 const rv={...revision}
 fields(rv.table,[rv.keyColumn,rv.column])
 const revRead=db.prepare('SELECT '+quote(rv.keyColumn)+' AS "__key", '+quote(rv.column)+' AS "__rev" FROM main.'+quote(rv.table)+' WHERE '+quote(rv.keyColumn)+' COLLATE BINARY = ? LIMIT 2')
 const revWrite=db.prepare('UPDATE OR ABORT main.'+quote(rv.table)+' SET '+quote(rv.column)+'=? WHERE '+quote(rv.keyColumn)+' COLLATE BINARY = ?')
 const mappings=entries.map(([field,c])=>{
  const view=exact(c,['view','scopeColumn','scopeValue','keyColumn','fields','writable'])
  check((view||exact(c,['table','scopeColumn','scopeValue','keyColumn','fields','writable']))&&name(view?c.view:c.table)&&name(c.scopeColumn)&&name(c.keyColumn)&&key(c.scopeValue)&&Array.isArray(c.fields)&&c.fields.length>=1&&c.fields.length<=MAX_FIELDS&&c.fields.includes(c.keyColumn)&&Array.isArray(c.writable)&&unique(c.writable)&&c.writable.every(f=>f!==c.keyColumn&&c.fields.includes(f)),'invalid scoped collection mapping')
  const m={...c,fields:[...c.fields],writable:[...c.writable],field}
  check(!view||m.writable.length===0,'view collections are read-only')
  const source=view?m.view:m.table
  fields(source,[m.scopeColumn,...m.fields],view?'view':'table')
  if(view)m.viewDefinition=viewDefinition(source)
  const table='main.'+quote(source),where=quote(m.scopeColumn)+' COLLATE BINARY = ?'
  m.read=db.prepare('SELECT '+m.fields.map(quote).join(',')+','+quote(m.scopeColumn)+' AS "__scope" FROM '+table+' WHERE '+where+' ORDER BY '+quote(m.keyColumn)+' COLLATE BINARY LIMIT '+(MAX_ROWS+1))
  m.write=m.writable.length?db.prepare('UPDATE OR ABORT '+table+' SET '+m.writable.map(f=>quote(f)+'=?').join(',')+' WHERE '+where+' AND '+quote(m.keyColumn)+' COLLATE BINARY = ?'):null
  return m
 })
 const totals=db.prepare('SELECT CAST(total_changes() AS TEXT) AS n'),changes=()=>BigInt(totals.all()[0].n)
 function readState(){
  const rev=revRead.all(rv.key)
  check(rev.length===1&&rev[0].__key===rv.key&&num(rev[0].__rev),'invalid revision row')
  const state={revision:rev[0].__rev};let count=0
  for(const m of mappings){
   if(m.view!==undefined)check(viewDefinition(m.view)===m.viewDefinition,'projection view definition changed')
   const rows=m.read.all(m.scopeValue),keys=new Set();count+=rows.length
   check(count<=MAX_ROWS,'projection row limit exceeded')
   state[m.field]=rows.map(r=>{
    check(r.__scope===m.scopeValue&&key(r[m.keyColumn])&&m.fields.every(f=>scalar(r[f])),'invalid projected row')
    const k=raw(r[m.keyColumn]);check(!keys.has(k),'duplicate collection key');keys.add(k)
    return Object.fromEntries(m.fields.map(f=>[f,r[f]]))
   })
  }
  return state
 }
 function writeState(_db,next,prior){
  check(exact(next,['revision',...mappings.map(m=>m.field)])&&num(next.revision),'invalid projection state shape')
  const pending=[]
  for(const m of mappings){
   const a=prior[m.field],b=next[m.field]
   check(Array.isArray(b)&&b.length===a.length,'collection membership changed')
   for(let i=0;i<a.length;i++){
    const old=a[i],row=b[i]
    check(exact(row,m.fields)&&m.fields.every(f=>scalar(row[f]))&&row[m.keyColumn]===old[m.keyColumn]&&m.fields.every(f=>m.writable.includes(f)||row[f]===old[f]),'collection key or read-only field changed')
    if(m.writable.some(f=>row[f]!==old[f]))pending.push([m, row])
   }
  }
  const before=changes()
  for(const [m,row] of pending)check(one(m.write.run(...m.writable.map(f=>row[f]),m.scopeValue,row[m.keyColumn]).changes),'collection write did not affect exactly one row')
  check(one(revWrite.run(next.revision,rv.key).changes),'revision write did not affect exactly one row')
  check(changes()-before===BigInt(pending.length+1),'unexpected projection side-effect rows')
 }
 // Bind this exact projection mapping to the explicit resource's journal.
 // Field and SET declaration order is immaterial; collection execution order
 // can affect SQL constraints, so retain it. Typed keys stay typed in raw().
 const binding={schema:'janus.sqlite-table-projection/1',fingerprint:createHash('sha256').update(raw({
  resource,revision:rv,collections:mappings.map(m=>({field:m.field,...(m.view===undefined?{table:m.table}:{view:m.view,viewDefinition:m.viewDefinition}),scopeColumn:m.scopeColumn,scopeValue:m.scopeValue,keyColumn:m.keyColumn,fields:[...m.fields].sort(),writable:[...m.writable].sort()}))
 })).digest('hex')}
 const store=sqliteProjectionStore(db,{resource,readState,writeState})
 const matches=m=>exact(m,['schema','fingerprint'])&&m.schema===binding.schema&&m.fingerprint===binding.fingerprint
 function verify(pair){
  check(pair?.resource===resource,'projection resource mismatch')
  if(pair.journal===null)check(pair.meta===undefined,'invalid projection enrollment')
  else {
   check(typeof pair.journal==='string'&&matches(JSON.parse(pair.journal)?.tableProjection)&&matches(pair.meta?.tableProjection),'projection mapping identity mismatch')
  }
  return pair
 }
 return Object.freeze({
  async read(){return Object.defineProperty(verify(await store.read()),'mappingFingerprint',{value:binding.fingerprint,enumerable:true,writable:false,configurable:false})},
  async commit(prior,next){
   check(record(prior)&&Object.hasOwn(prior,'mappingFingerprint')&&prior.mappingFingerprint===binding.fingerprint,'projection mapping identity mismatch')
   verify(prior)
   check(record(next?.meta)&&(!Object.hasOwn(next.meta,'tableProjection')||matches(next.meta.tableProjection)),'projection mapping identity mismatch')
   return store.commit(prior,{...next,meta:{...next.meta,tableProjection:binding}})
  }
 })
}
