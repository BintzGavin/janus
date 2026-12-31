// A cooperating independent writer, with no Janus import or service access.
import fs from 'node:fs'
import {dirname} from 'node:path'
import {randomUUID} from 'node:crypto'
import {spawnSync} from 'node:child_process'
const [file,value]=process.argv.slice(2)
const n=Number(value)
if(!Number.isSafeInteger(n)||n<1)throw Error('bad capacity')
const fd=fs.openSync(file+'.janus.lock','a+',0o600)
try{
  if(spawnSync('flock',['-xn','3'],{stdio:['ignore','ignore','ignore',fd]}).status!==0)throw Error('busy')
  const d=JSON.parse(fs.readFileSync(file))
  d.capacity=n
  d.revision++
  const tmp=file+'.'+randomUUID()
  fs.writeFileSync(tmp,JSON.stringify(d)+'\n',{flag:'wx',mode:0o600,flush:true})
  fs.renameSync(tmp,file)
  const dir=fs.openSync(dirname(file),'r')
  try{fs.fsyncSync(dir)}finally{fs.closeSync(dir)}
}finally{fs.closeSync(fd)}
