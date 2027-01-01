// A reusable document CAS over one application-owned SQLite row.
// The caller supplies and retains its idle DatabaseSync connection.
import {check,record,raw} from './jh1.mjs'

export function sqliteDocumentStore(db,{table,id}={}){
  check(typeof table==='string'&&/^[a-zA-Z][a-zA-Z0-9_]*$/.test(table)&&!/^sqlite_/i.test(table),'invalid document table')
  check(typeof id==='string'&&id.length>=1&&id.length<=128&&id.isWellFormed()&&!id.includes('\0'),'invalid document ID')
  const q='"'+table+'"'
  const select=db.prepare('SELECT body FROM '+q+' WHERE id COLLATE BINARY = ? LIMIT 2')
  const update=db.prepare('UPDATE OR ABORT '+q+' SET body = ? WHERE id COLLATE BINARY = ? AND body COLLATE BINARY = ?')
  const total=db.prepare('SELECT CAST(total_changes() AS TEXT) AS n')
  const idle=()=>check(db.isTransaction===false,'use an idle application SQLite connection')
  function text(){
    const rows=select.all(id)
    check(rows.length===1&&typeof rows[0].body==='string','expected exactly one existing JSON text document')
    return rows[0].body
  }
  function read(){
    idle()
    const body=text(),doc=JSON.parse(body)
    check(record(doc),'expected JSON document object')
    const {_janus:meta,...state}=doc
    raw(state)
    return {state,meta,text:body}
  }
  function commit(base,next){
    idle()
    check(typeof base?.text==='string'&&record(next?.state)&&!Object.hasOwn(next.state,'_janus'),'invalid document replacement')
    raw(next.state)
    const body=JSON.stringify({...next.state,_janus:next.meta})
    db.exec('BEGIN IMMEDIATE')
    try{
      if(text()!==base.text){db.exec('ROLLBACK');return false}
      const before=BigInt(total.all()[0].n)
      check([1,1n].includes(update.run(body,id,base.text).changes),'document update did not affect exactly one row')
      check(text()===body,'document write changed unexpectedly')
      // Include ordinary trigger and foreign-key mutations, not just the
      // direct UPDATE rowcount. Keep the exact row and receipt atomic.
      check(BigInt(total.all()[0].n)-before===1n,'document update changed other SQLite rows')
      db.exec('COMMIT')
      return true
    }catch(e){
      // Only roll back a still-active transaction; never retry a possibly
      // published change after an uncertain failure.
      if(db.isTransaction)db.exec('ROLLBACK')
      throw e
    }
  }
  return Object.freeze({read,commit})
}
