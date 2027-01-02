// One application-owned SQLite revision and several existing JSON documents.
// No schema creation, hidden document fields, network or transaction ownership.
import {createHash} from 'node:crypto'
import {check,record,raw,num} from './jh1.mjs'
import {uniqueJSON,jsonValue} from './janus_storage_frame.mjs'
import {sqliteTextIdentityProjectionStore} from './janus_sqlite_projection.mjs'
const name=s=>typeof s==='string'&&/^[A-Za-z][A-Za-z0-9_]{0,63}$/.test(s)
const reserved=s=>['revision','constructor','prototype','_janus'].includes(s)
const quote=s=>'"'+s+'"'
const key=v=>Number.isSafeInteger(v)&&!Object.is(v,-0)||typeof v==='string'&&v.isWellFormed()&&!v.includes('\0')&&Buffer.byteLength(v)<=4096
const exact=(o,ks)=>record(o)&&Object.keys(o).length===ks.length&&ks.every(k=>Object.hasOwn(o,k))
const one=n=>n===1||n===1n
const document=v=>record(v)||Array.isArray(v)
const limit=1024*1024
const hash=s=>createHash('sha256').update(s).digest('hex')
/* JSON.parse may round a non-integer decimal to a safe integer (including
   underflow to zero). Prove the stored lexeme is mathematically integral
   before accepting it into the safe-integer policy domain. Grammar and
   duplicate checks remain with the existing strict parser. Exponent
   saturation is safe because the complete input is bounded by limit. */
function exactIntegerTokens(text){
  const digit=c=>c>='0'&&c<='9'
  for(let i=0;i<text.length;i++){
    if(text[i]==='"'){
      for(i++;i<text.length;i++){
        if(text[i]==='\\'){i++;continue}
        if(text[i]==='"')break
      }
      continue
    }
    if(text[i]!=='-'&&!digit(text[i]))continue
    const start=i
    while(i+1<text.length&&/[0-9.eE+-]/.test(text[i+1]))i++
    const token=text.slice(start,i+1),negative=token[0]==='-'
    const e=token.search(/[eE]/),mantissa=token.slice(negative?1:0,e<0?undefined:e)
    const dot=mantissa.indexOf('.'),fraction=dot<0?0:mantissa.length-dot-1
    const digits=dot<0?mantissa:mantissa.slice(0,dot)+mantissa.slice(dot+1)
    let a=0,b=digits.length
    while(a<b&&digits[a]==='0')a++
    if(a===b){check(!negative,'JSON document number is not an exact safe integer');continue}
    while(b>a&&digits[b-1]==='0')b--
    const exponent=e<0?0:Math.max(-limit-32,Math.min(limit+32,Number(token.slice(e+1))))
    const shift=exponent-fraction+digits.length-b
    check(shift>=0&&b-a+shift<=16,'JSON document number is not an exact safe integer')
    const value=Number(digits.slice(a,b)+'0'.repeat(shift))*(negative?-1:1)
    check(Number.isSafeInteger(value)&&value===Number(token),'JSON document number is not an exact safe integer')
  }
}

export function sqliteJSONDocumentProjectionStore(db,{resource,revision,group,documents}={}){
  check(db?.isTransaction===false,'use an idle application SQLite connection')
  check(name(group)&&!reserved(group)&&record(documents),'invalid JSON document group')
  const entries=Object.entries(documents).sort(([a],[b])=>a<b?-1:a>b?1:0)
  check(entries.length>=2&&entries.length<=8&&entries.every(([n])=>name(n)&&!reserved(n)),'expected 2–8 named JSON documents')
  const schemaRead=db.prepare("SELECT sql FROM main.sqlite_schema WHERE type='table' AND name COLLATE BINARY=? LIMIT 2")
  const tableKind=db.prepare("SELECT type FROM pragma_table_list WHERE schema='main' AND name COLLATE BINARY=?")
  const triggers=['main','temp'].map(s=>db.prepare("SELECT 1 FROM "+s+".sqlite_schema WHERE type='trigger' AND tbl_name COLLATE NOCASE=?"))
  const tables=new Map(),targets=new Set()
  function definition(table){
    const rows=schemaRead.all(table),kind=tableKind.all(table)
    check(rows.length===1&&typeof rows[0].sql==='string'&&rows[0].sql.isWellFormed()&&kind.length===1&&kind[0].type==='table','expected ordinary main table')
    check(triggers.every(stmt=>stmt.all(table).length===0),'JSON document table must have no triggers')
    return hash(rows[0].sql)
  }
  function environment(){
    check(db.prepare("PRAGMA main.encoding").get().encoding==='UTF-8','JSON document projection requires UTF-8 database encoding')
    check(one(db.prepare('PRAGMA foreign_keys').get().foreign_keys),'JSON document projection requires foreign_keys ON')
  }
  environment()
  function mapping(m,rev){
    check(exact(m,['table','keys','column'])&&name(m.table)&&!/^sqlite_/i.test(m.table)&&m.table.toLowerCase()!=='janus_projection_journal'&&name(m.column)&&record(m.keys),'invalid JSON document mapping')
    const {table,column}=m,cols=Object.keys(m.keys).sort(),values=cols.map(c=>m.keys[c])
    check(cols.length>=1&&cols.length<=8&&cols.every(c=>name(c)&&c.toLowerCase()!==column.toLowerCase())&&new Set(cols.map(c=>c.toLowerCase())).size===cols.length&&values.every(key),'invalid JSON document key mapping')
    const def=definition(table),lower=table.toLowerCase(),known=tables.get(lower)
    if(known)check(known.table===table&&known.definition===def&&raw(known.cols)===raw(cols),'repeated JSON document table requires exact same key columns')
    else tables.set(lower,{table,definition:def,cols})
    const fields=db.prepare('PRAGMA main.table_xinfo('+quote(table)+')').all()
    const actual=new Set(fields.filter(r=>r.hidden===0||r.hidden===0n).map(r=>r.name))
    check(actual.has(column)&&cols.every(c=>actual.has(c)),'invalid JSON document table fields')
    const keys=Object.fromEntries(cols.map((c,i)=>[c,values[i]]))
    const canonical={table,column,keys,tableDefinition:def}
    const target=raw([table,column,keys])
    check(!targets.has(target),'duplicate JSON document target');targets.add(target)
    const tableSQL='main.'+quote(table),body=quote(column),where=cols.map(c=>quote(c)+' COLLATE BINARY = ?').join(' AND ')
    const selected=cols.map((c,i)=>quote(c)+' AS "__key'+i+'",typeof('+quote(c)+') AS "__keytype'+i+'"').join(',')
    const field=rev?body+' AS "__value"':'CASE WHEN length(CAST('+body+' AS BLOB))<='+limit+' THEN CAST('+body+' AS BLOB) ELSE NULL END AS "__value"'
    const read=db.prepare('SELECT '+selected+',typeof('+body+') AS "__kind",'+field+' FROM '+tableSQL+' WHERE '+where+' LIMIT 2')
    // A shared physical row is updated in one statement for all changed
    // columns, including a same-row revision. This preserves row CHECKs.
    return {canonical,read,values,cols,tableSQL,where,body,rev,rowIdentity:raw([table,keys])}
  }
  const rv=mapping(revision,true)
  const mappings=entries.map(([field,m])=>({field,...mapping(m,false)}))
  const totals=db.prepare('SELECT CAST(total_changes() AS TEXT) AS n'),changes=()=>BigInt(totals.all()[0].n)
  const decoder=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true})
  function selected(m,kind){
    const rows=m.read.all(...m.values)
    check(rows.length===1&&m.cols.every((_,i)=>rows[0]['__key'+i]===m.values[i]&&rows[0]['__keytype'+i]===(typeof m.values[i]==='number'?'integer':'text')),'expected exactly one typed JSON document row')
    const row=rows[0]
    check(row.__kind===kind,'unexpected JSON document storage type')
    return row.__value
  }
  function readAll(){
    environment()
    for(const m of tables.values())check(definition(m.table)===m.definition,'JSON document table definition changed')
    const revision=selected(rv,'integer');check(num(revision),'invalid JSON document revision')
    const docs={},texts=[];let size=0
    for(const m of mappings){
      const bytes=selected(m,'text')
      check(bytes instanceof Uint8Array&&bytes.byteLength<=limit-size,'JSON document total text limit exceeded')
      size+=bytes.byteLength
      const text=decoder.decode(bytes),value=JSON.parse(text)
      uniqueJSON(text);exactIntegerTokens(text);jsonValue(value);check(document(value),'expected JSON object or array')
      docs[m.field]=value;texts.push(text)
    }
    const state={revision,[group]:docs}
    raw(state)
    return {state,texts,identity:JSON.stringify(texts)}
  }
  function validateState(next){
    check(exact(next,['revision',group])&&num(next.revision)&&exact(next[group],mappings.map(m=>m.field)),'invalid JSON document projection shape')
    jsonValue(next)
    raw(next)
    check(mappings.every(m=>document(next[group][m.field])),'expected JSON object or array')
  }
  function writeState(_db,next){
    validateState(next)
    const old=readAll(),texts=mappings.map((m,i)=>raw(old.state[group][m.field])===raw(next[group][m.field])?old.texts[i]:JSON.stringify(next[group][m.field]))
    check(texts.reduce((n,s)=>n+Buffer.byteLength(s),0)<=limit,'JSON document total text limit exceeded')
    const pending=new Map()
    function add(m,value,prior){
      if(!pending.has(m.rowIdentity))pending.set(m.rowIdentity,[])
      pending.get(m.rowIdentity).push({m,value,prior})
    }
    for(const [i,m] of mappings.entries()){
      if(texts[i]!==old.texts[i])add(m,texts[i],Buffer.from(old.texts[i],'utf8'))
    }
    add(rv,next.revision,old.state.revision)
    const before=changes()
    for(const items of pending.values()){
      const m=items[0].m
      const updates=items.map(({m})=>m.body+'=?').join(',')
      const previous=items.map(({m})=>m.rev?'typeof('+m.body+")='integer' AND "+m.body+'=?':'typeof('+m.body+")='text' AND CAST("+m.body+' AS BLOB)=?').join(' AND ')
      const stmt=db.prepare('UPDATE OR ABORT '+m.tableSQL+' SET '+updates+' WHERE '+m.where+' AND '+previous)
      check(one(stmt.run(...items.map(x=>x.value),...m.values,...items.map(x=>x.prior)).changes),'JSON document write did not affect exactly one row')
    }
    check(changes()-before===BigInt(pending.size),'unexpected JSON document side-effect rows')
    const after=readAll()
    check(after.identity===JSON.stringify(texts)&&raw(after.state)===raw(next),'JSON document update changed unexpectedly')
  }
  const binding={schema:'janus.sqlite-json-document-projection/1',fingerprint:hash(raw({resource,revision:rv.canonical,group,documents:Object.fromEntries(mappings.map(m=>[m.field,m.canonical]))}))}
  const store=sqliteTextIdentityProjectionStore(db,{resource,readState:readAll,writeState})
  const matches=m=>exact(m,['schema','fingerprint'])&&m.schema===binding.schema&&m.fingerprint===binding.fingerprint
  function verify(pair){
    check(pair?.resource===resource&&typeof pair.projectionIdentity==='string','JSON document resource mismatch')
    if(pair.journal===null)check(pair.meta===undefined,'invalid JSON document enrollment')
    else check(typeof pair.journal==='string'&&matches(JSON.parse(pair.journal)?.jsonDocumentProjection)&&matches(pair.meta?.jsonDocumentProjection),'JSON document mapping identity mismatch')
    return pair
  }
  return Object.freeze({
    async read(){return Object.defineProperty(verify(await store.read()),'mappingFingerprint',{value:binding.fingerprint,enumerable:true,writable:false,configurable:false})},
    async commit(prior,next){
      check(record(prior)&&Object.hasOwn(prior,'mappingFingerprint')&&prior.mappingFingerprint===binding.fingerprint,'JSON document mapping identity mismatch')
      verify(prior)
      check(record(next?.meta)&&(!Object.hasOwn(next.meta,'jsonDocumentProjection')||matches(next.meta.jsonDocumentProjection)),'JSON document mapping identity mismatch')
      validateState(next.state)
      return store.commit(prior,{...next,meta:{...next.meta,jsonDocumentProjection:binding}})
    }
  })
}
