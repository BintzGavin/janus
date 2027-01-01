// Application-owned normalized SQLite projection + dedicated journal row.
import {check,record,raw,num} from './jh1.mjs'

export function sqliteProjectionStore(db,{resource,readState,writeState}={}){
  check(typeof resource==='string'&&resource.length>=1&&resource.length<=128&&resource.isWellFormed()&&!resource.includes('\0'),'invalid projection resource')
  check(typeof readState==='function'&&typeof writeState==='function','expected trusted projection callbacks')
  const select=db.prepare('SELECT body FROM main.janus_projection_journal WHERE resource COLLATE BINARY = ? LIMIT 2')
  const insert=db.prepare('INSERT INTO main.janus_projection_journal(resource,body) VALUES (?,?)')
  const update=db.prepare('UPDATE OR ABORT main.janus_projection_journal SET body=? WHERE resource COLLATE BINARY = ? AND body COLLATE BINARY = ?')
  const total=db.prepare('SELECT CAST(total_changes() AS TEXT) AS n')
  const changes=()=>BigInt(total.all()[0].n)
  const idle=()=>check(db.isTransaction===false,'use an idle application SQLite connection')
  const active=()=>check(db.isTransaction===true,'projection callback must retain the transaction')
  function stateText(state){
    check(record(state)&&num(state.revision)&&!Object.hasOwn(state,'_janus'),'invalid projected application state')
    return raw(state)
  }
  function snapshot(){
    active();const before=changes()
    const rows=select.all(resource)
    check(rows.length<=1&&(rows.length===0||typeof rows[0].body==='string'),'invalid projection journal row')
    const journal=rows.length?rows[0].body:null
    const state=JSON.parse(stateText(readState(db)))
    active();check(changes()===before,'projection read must not write')
    const meta=journal===null?undefined:JSON.parse(journal)
    check(journal===null||record(meta),'invalid projection journal')
    return {state,meta,resource,journal}
  }
  function rollback(){if(db.isTransaction)db.exec('ROLLBACK')}
  async function read(){
    idle();db.exec('BEGIN')
    try{const value=snapshot();db.exec('ROLLBACK');return value}
    catch(e){rollback();throw e}
  }
  async function commit(prior,next){
    idle()
    check(prior?.resource===resource&&(prior.journal===null||typeof prior.journal==='string')&&record(next?.meta),'invalid projection replacement')
    const oldState=stateText(prior.state),newState=stateText(next.state),body=JSON.stringify(next.meta)
    db.exec('BEGIN IMMEDIATE')
    try{
      const now=snapshot()
      if(now.journal!==prior.journal||stateText(now.state)!==oldState){db.exec('ROLLBACK');return false}
      if(newState!==oldState){
        check(next.state.revision===now.state.revision+1,'expected exactly one projection revision')
        const ret=writeState(db,JSON.parse(newState),JSON.parse(oldState))
        check(ret===undefined,'projection write must be synchronous and return nothing')
        const mapped=snapshot()
        check(stateText(mapped.state)===newState&&mapped.journal===now.journal,'projection mapper did not produce exactly the requested state')
      }
      const before=changes()
      const n=now.journal===null?insert.run(resource,body).changes:update.run(body,resource,now.journal).changes
      check((n===1||n===1n)&&changes()-before===1n,'projection journal write must change exactly one row')
      const final=snapshot()
      check(final.journal===body&&stateText(final.state)===newState,'projection write changed unexpectedly')
      db.exec('COMMIT');return true
    }catch(e){rollback();throw e}
  }
  return Object.freeze({read,commit})
}
