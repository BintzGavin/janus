// Cooperating local writers share a persistent lock inode. Atomic rename publishes one JSON object.
import fs from 'node:fs'
import {dirname} from 'node:path'
import {randomUUID} from 'node:crypto'
import {spawnSync} from 'node:child_process'
import {check,record,raw} from './jh1.mjs'

export function fileStore(path){
  const stat=fs.lstatSync(path)
  check(stat.isFile()&&stat.nlink===1,'use a dedicated regular JSON file')
  function read(){
    const text=fs.readFileSync(path,'utf8')
    const value=JSON.parse(text)
    check(record(value),'expected object at document root')
    const {_janus:meta,...state}=value
    raw(state)
    return {state,meta,text}
  }
  function commit(base,next){
    const fd=fs.openSync(path+'.janus.lock','a+',0o600)
    try{
      check(spawnSync('flock',['-xn','3'],{stdio:['ignore','ignore','ignore',fd]}).status===0,'file owner busy or flock unavailable')
      if(fs.readFileSync(path,'utf8')!==base.text)return false
      check(record(next.state)&&!Object.hasOwn(next.state,'_janus'),'reserved _janus field')
      raw(next.state)
      const tmp=path+'.'+randomUUID()
      fs.writeFileSync(tmp,JSON.stringify({...next.state,_janus:next.meta})+'\n',{flag:'wx',mode:0o600,flush:true})
      fs.renameSync(tmp,path)
      const dir=fs.openSync(dirname(path),'r')
      try{fs.fsyncSync(dir)}finally{fs.closeSync(dir)}
      return true
    }finally{fs.closeSync(fd)}
  }
  return {read,commit}
}
