import fs from 'node:fs'
import {join,resolve,dirname} from 'node:path'
import {pathToFileURL} from 'node:url'
import {spawnSync} from 'node:child_process'
import {DatabaseSync} from 'node:sqlite'
import {randomUUID,createHash} from 'node:crypto'
import {check,raw,hash} from './jh1.mjs'

export const read=path=>JSON.parse(fs.readFileSync(path))
const digest=path=>createHash('sha256').update(fs.readFileSync(path)).digest('hex')
const sync=path=>{const f=fs.openSync(path,'r');try{fs.fsyncSync(f)}finally{fs.closeSync(f)}}
function atomic(path,object){
  const tmp=path+'.'+randomUUID()
  fs.writeFileSync(tmp,JSON.stringify(object),{mode:0o600,flag:'wx',flush:true})
  fs.renameSync(tmp,path)
  sync(dirname(path))
}
function acquire(work){
  const fd=fs.openSync(join(work,'identity.json'),'r')
  if(spawnSync('flock',['-xn','3'],{stdio:['ignore','ignore','ignore',fd]}).status!==0){
    fs.closeSync(fd)
    throw Error('workspace busy or flock unavailable')
  }
  return ()=>fs.closeSync(fd)
}
function openDB(path){
  check(fs.statSync(path).isFile(),'missing state')
  const db=new DatabaseSync(path)
  db.exec('PRAGMA synchronous=FULL; PRAGMA busy_timeout=1500')
  return db
}

export function register(work,source,seed){
  const pathSpec=typeof source==='string',spec=pathSpec?read(source):source,app=resolve(pathSpec?dirname(source):'.',spec.app)
  check(['json','sqlite'].includes(spec.store)&&app.endsWith('.mjs')&&spec.gate&&spec.clock,'expected Node .mjs and json or sqlite spec')
  const identity={v:1,owner:randomUUID(),spec,source:digest(app)}
  const binding=hash(identity)
  fs.mkdirSync(work,{mode:0o700})
  fs.copyFileSync(app,join(work,'app.mjs'),fs.constants.COPYFILE_EXCL)
  if(spec.store==='sqlite'){
    check(!fs.existsSync(seed+'-wal')&&!fs.existsSync(seed+'-journal'),'close and checkpoint the seed first')
    const path=join(work,'app.db')
    fs.copyFileSync(seed,path,fs.constants.COPYFILE_EXCL)
    const db=openDB(path)
    try{
      db.exec('BEGIN IMMEDIATE; CREATE TABLE janus_binding(binding TEXT PRIMARY KEY); CREATE TABLE janus_reviews(id TEXT PRIMARY KEY,body TEXT NOT NULL)')
      db.prepare('INSERT INTO janus_binding VALUES (?)').run(binding)
      db.exec('COMMIT')
    }finally{db.close()}
  }else atomic(join(work,'app.json'),{binding,data:read(seed),reviews:[]})
  atomic(join(work,'identity.json'),identity)
  return identity
}

export async function connect(work){
  const path=join(work,'app.mjs'), identity=read(join(work,'identity.json'))
  const {spec}=identity, binding=hash(identity)
  check((identity.v===1||(identity.v===2&&identity.origin?.format==='recheck/1'&&spec.store==='sqlite'))&&digest(path)===identity.source,'unsupported project or changed adapter')
  const app=await import(pathToFileURL(resolve(path)).href+'?source='+identity.source)
  for(const key of ['view','quote','apply','undo'])check(typeof app[key]==='function','missing '+key)
  let db,unlock
  if(spec.store==='sqlite')db=openDB(join(work,'app.db'))
  else unlock=acquire(work)
  function transaction(write,fn){
    if(!db){
      const p=join(work,'app.json'),doc=read(p)
      check(doc.binding===binding,'wrong owner')
      let dirty=false
      const result=fn(doc.data,{
        get:id=>doc.reviews.find(r=>r.id===id),latest:()=>doc.reviews.at(-1),
        all:()=>doc.reviews,
        insert:r=>{doc.reviews.push(r);dirty=true},
        update:r=>{doc.reviews[doc.reviews.findIndex(x=>x.id===r.id)]=r;dirty=true}
      })
      if(dirty){check(write,'read operation');atomic(p,doc)}
      return result
    }
    db.exec(write?'BEGIN IMMEDIATE':'BEGIN')
    try{
      check(db.prepare('SELECT binding FROM janus_binding').get()?.binding===binding,'wrong owner')
      const parse=r=>r&&JSON.parse(r.body)
      const result=fn(db,{
        get:id=>parse(db.prepare('SELECT body FROM janus_reviews WHERE id=?').get(id)),
        latest:()=>parse(db.prepare('SELECT body FROM janus_reviews ORDER BY rowid DESC LIMIT 1').get()),
        all:()=>db.prepare('SELECT body FROM janus_reviews ORDER BY rowid').all().map(parse),
        insert:r=>db.prepare('INSERT INTO janus_reviews VALUES(?,?)').run(r.id,JSON.stringify(r)),
        update:r=>db.prepare('UPDATE janus_reviews SET body=? WHERE id=?').run(JSON.stringify(r),r.id)
      })
      db.exec(write?'COMMIT':'ROLLBACK')
      return result
    }catch(e){if(db.isTransaction)db.exec('ROLLBACK');throw e}
  }
  let archive=[]
  if(identity.v===2){
    try{
      archive=db.prepare('SELECT body FROM janus_archive ORDER BY rowid').all().map(row=>JSON.parse(row.body))
      check(archive.length===identity.origin.count&&hash(archive.map(x=>hash(x)))===identity.origin.anchor,'incomplete imported history')
    }catch(e){db.close();throw e}
  }
  return {app,identity,archive,transaction,close(){db?.close();unlock?.()}}
}
