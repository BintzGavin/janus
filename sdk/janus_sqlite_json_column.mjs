// Existing SQLite JSON column + separate application-owned projection journal.
// No schema changes or metadata in the application's business JSON.
import {createHash} from 'node:crypto'
import {check,record,raw,num} from './jh1.mjs'
import {uniqueJSON,jsonValue} from './janus_storage_frame.mjs'
import {sqliteTextIdentityProjectionStore} from './janus_sqlite_projection.mjs'
const name=s=>typeof s==='string'&&/^[A-Za-z][A-Za-z0-9_]{0,63}$/.test(s)
const quote=s=>'"'+s+'"'
const key=v=>Number.isSafeInteger(v)&&!Object.is(v,-0)||typeof v==='string'&&v.isWellFormed()&&!v.includes('\0')&&Buffer.byteLength(v)<=4096
const one=n=>n===1||n===1n
const exact=(o,ks)=>record(o)&&Object.keys(o).length===ks.length&&ks.every(k=>Object.hasOwn(o,k))
const limit=1024*1024
const hash=text=>createHash('sha256').update(text).digest('hex')
export function sqliteJSONColumnStore(db,{resource,table,keys,column}={}){
  check(db?.isTransaction===false,'use an idle application SQLite connection')
  check(name(table)&&!/^sqlite_/i.test(table)&&table.toLowerCase()!=='janus_projection_journal'&&name(column)&&record(keys),'invalid JSON column mapping')
  const cols=Object.keys(keys).sort(),values=cols.map(c=>keys[c])
  check(cols.length>=1&&cols.length<=8&&cols.every(c=>name(c)&&c.toLowerCase()!==column.toLowerCase())&&new Set(cols.map(c=>c.toLowerCase())).size===cols.length&&values.every(key),'invalid JSON column key mapping')
  const schemaRead=db.prepare("SELECT sql FROM main.sqlite_schema WHERE type='table' AND name COLLATE BINARY=? LIMIT 2")
  const tableKind=db.prepare("SELECT type FROM pragma_table_list WHERE schema='main' AND name COLLATE BINARY=?")
  const triggers=['main','temp'].map(s=>db.prepare("SELECT 1 FROM "+s+".sqlite_schema WHERE type='trigger' AND tbl_name COLLATE NOCASE=?"))
  function definition(){
    const rows=schemaRead.all(table),kind=tableKind.all(table)
    check(rows.length===1&&typeof rows[0].sql==='string'&&rows[0].sql.isWellFormed()&&kind.length===1&&kind[0].type==='table','expected ordinary main table')
    check(triggers.every(stmt=>stmt.all(table).length===0),'JSON column table must have no triggers')
    check(db.prepare("PRAGMA main.encoding").get().encoding==='UTF-8','JSON column projection requires UTF-8 database encoding')
    return hash(rows[0].sql)
  }
  const pinnedDefinition=definition()
  const info=db.prepare('PRAGMA main.table_xinfo('+quote(table)+')').all()
  const actual=new Set(info.filter(r=>r.hidden===0||r.hidden===0n).map(r=>r.name))
  check(actual.has(column)&&cols.every(c=>actual.has(c)),'invalid JSON column table fields')
  const tableSQL='main.'+quote(table),body=quote(column),where=cols.map(c=>quote(c)+' COLLATE BINARY = ?').join(' AND ')
  const selected=cols.map((c,i)=>quote(c)+' AS "__key'+i+'",typeof('+quote(c)+') AS "__keytype'+i+'"').join(',')
  const read=db.prepare('SELECT '+selected+',typeof('+body+') AS "__kind",CASE WHEN length(CAST('+body+' AS BLOB))<='+limit+' THEN CAST('+body+' AS BLOB) ELSE NULL END AS "__bytes" FROM '+tableSQL+' WHERE '+where+' LIMIT 2')
  const write=db.prepare('UPDATE OR ABORT '+tableSQL+' SET '+body+'=? WHERE '+where+' AND typeof('+body+")='text' AND CAST("+body+' AS BLOB)=?')
  const totals=db.prepare('SELECT CAST(total_changes() AS TEXT) AS n'),changes=()=>BigInt(totals.all()[0].n)
  const decoder=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true})
  function row(){
    check(definition()===pinnedDefinition,'JSON column table definition changed')
    const rows=read.all(...values)
    check(rows.length===1&&cols.every((_,i)=>rows[0]['__key'+i]===values[i]&&rows[0]['__keytype'+i]===(typeof values[i]==='number'?'integer':'text')),'expected exactly one typed JSON column row')
    const r=rows[0]
    check(r.__kind==='text'&&r.__bytes instanceof Uint8Array&&r.__bytes.byteLength<=limit,'expected bounded JSON TEXT column')
    const text=decoder.decode(r.__bytes),state=JSON.parse(text)
    uniqueJSON(text);jsonValue(state)
    check(record(state)&&num(state.revision)&&!Object.hasOwn(state,'_janus'),'invalid JSON column application state')
    raw(state)
    return {state,identity:text}
  }
  function writeState(_db,next){
    const old=row(),text=JSON.stringify(next)
    check(Buffer.byteLength(text)<=limit,'JSON column size limit exceeded')
    const before=changes()
    check(one(write.run(text,...values,Buffer.from(old.identity,'utf8')).changes)&&changes()-before===1n,'JSON column update changed unexpected rows')
    const after=row()
    check(after.identity===text&&raw(after.state)===raw(next),'JSON column update changed unexpectedly')
  }
  const binding={schema:'janus.sqlite-json-column/1',fingerprint:hash(raw({resource,table,column,keys:Object.fromEntries(cols.map((c,i)=>[c,values[i]])),tableDefinition:pinnedDefinition}))}
  const store=sqliteTextIdentityProjectionStore(db,{resource,readState:row,writeState})
  const matches=m=>exact(m,['schema','fingerprint'])&&m.schema===binding.schema&&m.fingerprint===binding.fingerprint
  function verify(pair){
    check(pair?.resource===resource&&typeof pair.projectionIdentity==='string','JSON column resource mismatch')
    if(pair.journal===null)check(pair.meta===undefined,'invalid JSON column enrollment')
    else check(typeof pair.journal==='string'&&matches(JSON.parse(pair.journal)?.jsonColumnProjection)&&matches(pair.meta?.jsonColumnProjection),'JSON column mapping identity mismatch')
    return pair
  }
  return Object.freeze({
    async read(){return Object.defineProperty(verify(await store.read()),'mappingFingerprint',{value:binding.fingerprint,enumerable:true,writable:false,configurable:false})},
    async commit(prior,next){
      check(record(prior)&&Object.hasOwn(prior,'mappingFingerprint')&&prior.mappingFingerprint===binding.fingerprint,'JSON column mapping identity mismatch')
      verify(prior)
      check(record(next?.meta)&&(!Object.hasOwn(next.meta,'jsonColumnProjection')||matches(next.meta.jsonColumnProjection)),'JSON column mapping identity mismatch')
      return store.commit(prior,{...next,meta:{...next.meta,jsonColumnProjection:binding}})
    }
  })
}
