// Link Handoff 1. Local trusted files and one leased Client at a time.
import fs from 'node:fs'
import {join} from 'node:path'
import {createHash,randomUUID} from 'node:crypto'

const limit=1024*1024
const check=(v,msg='invalid handoff')=>{if(!v)throw Error(msg)}
const num=n=>Number.isSafeInteger(n)&&n>=0
const record=x=>x!==null&&typeof x==='object'&&Object.getPrototypeOf(x)===Object.prototype
const fields=(x,names)=>check(record(x)&&Object.keys(x).sort().join('\n')===names.split(' ').sort().join('\n')&&
  names.split(' ').every(n=>Object.hasOwn(x,n)))
function encode(x,depth=0){
  check(depth<=48)
  if(x===null||typeof x==='boolean'||Number.isSafeInteger(x))return JSON.stringify(x)
  if(typeof x==='string'){
    check(x.isWellFormed())
    return JSON.stringify(x).replace(/[\x7f-\uffff]/g,s=>'\\u'+s.charCodeAt(0).toString(16).padStart(4,'0'))
  }
  if(Array.isArray(x))return '['+Array.from(x,v=>encode(v,depth+1)).join(',')+']'
  check(record(x))
  return '{'+Object.keys(x).sort().map(k=>{
    check(!/[^\x00-\x7f]/.test(k))
    return encode(k,depth+1)+':'+encode(x[k],depth+1)
  }).join(',')+'}'
}
function raw(x){
  const body=encode(x)
  check(body.length<=limit,'handoff too large')
  return body
}
const hash=x=>createHash('sha256').update(raw(x)).digest('hex')
export {raw,hash,record,check,num}
