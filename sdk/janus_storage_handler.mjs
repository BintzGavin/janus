// Strict producer framing for a trusted application's existing storage contract.
// No transaction, authentication, deadline, HTTP server or retry ownership.
import {check} from './jh1.mjs'
import {STORAGE_LIMIT} from './janus_storage_wire.mjs'

const own=(x,k)=>Object.hasOwn(x,k)
const object=x=>x!==null&&typeof x==='object'&&
  (Object.getPrototypeOf(x)===Object.prototype||Object.getPrototypeOf(x)===null)
const integerSafe=n=>Number.isFinite(n)&&!Object.is(n,-0)&&(!Number.isInteger(n)||Number.isSafeInteger(n))

// JSON.parse validates grammar but silently collapses duplicate keys. Scan the
// valid source once, retaining decoded keys for each currently open object.
function uniqueJSON(text){
  const open=[]
  for(let i=0;i<text.length;i++){
    const c=text[i]
    if(c==='{'){open.push(new Set());continue}
    if(c==='['){open.push(null);continue}
    if(c==='}'||c===']'){open.pop();continue}
    if(c==='"'){
      const start=i
      for(i++;i<text.length;i++){
        if(text[i]==='\\'){i++;continue}
        if(text[i]==='"')break
      }
      let j=i+1
      while(text[j]===' '||text[j]==='\t')j++
      if(text[j]===':'){
        const k=JSON.parse(text.slice(start,i+1)),keys=open.at(-1)
        check(keys&&!keys.has(k),'duplicate storage JSON key');keys.add(k)
      }
      continue
    }
    if(c==='-'||(c>='0'&&c<='9')){
      const start=i
      while(i+1<text.length&&/[0-9.eE+-]/.test(text[i+1]))i++
      check(integerSafe(Number(text.slice(start,i+1))),'invalid or unsafe storage JSON number')
    }
  }
}

// Reject values JSON.stringify would silently change/omit. Only ordinary
// JSON containers and data properties are required, not application objects.
function jsonValue(x,ancestors=new Set()){
  if(x===null||typeof x==='boolean')return
  if(typeof x==='number'){check(integerSafe(x),'invalid or unsafe storage JSON number');return}
  if(typeof x==='string'){check(x.isWellFormed(),'invalid storage JSON string');return}
  check(Array.isArray(x)?Object.getPrototypeOf(x)===Array.prototype:object(x),'invalid storage JSON value')
  check(!ancestors.has(x),'cyclic storage JSON value');ancestors.add(x)
  const keys=Object.keys(x),array=Array.isArray(x)
  check(!Object.getOwnPropertySymbols(x).length&&Object.getOwnPropertyNames(x).length===keys.length+(array?1:0),'non-JSON storage properties')
  if(array){
    check(keys.length===x.length,'invalid storage JSON array')
    for(let i=0;i<x.length;i++)check(own(x,i),'invalid storage JSON array')
  }
  for(const k of keys){
    check(k.isWellFormed(),'invalid storage JSON key')
    const d=Object.getOwnPropertyDescriptor(x,k)
    check(d&&own(d,'value'),'invalid storage JSON property')
    jsonValue(d.value,ancestors)
  }
  ancestors.delete(x)
}

function snapshot(x,requireMeta=false){
  check(object(x)&&own(x,'state')&&object(x.state)&&
    (!(requireMeta||own(x,'meta'))||own(x,'meta')&&object(x.meta)),'invalid storage snapshot')
}

/** One already bounded request body. The app owns its read and atomic CAS. */
export async function handleStorageFrame(frame,storage){
  check(storage&&typeof storage.read==='function'&&typeof storage.commit==='function','expected storage callbacks')
  check(frame instanceof Uint8Array&&frame.byteLength>0&&frame.byteLength<=STORAGE_LIMIT&&
    frame.at(-1)===10&&!frame.subarray(0,-1).includes(10)&&!frame.includes(13),'invalid storage request frame')
  let text,row
  try{
    text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(frame.subarray(0,-1))
    row=JSON.parse(text)
  }catch{throw Error('invalid storage request JSON')}
  uniqueJSON(text);jsonValue(row)
  check(object(row)&&Object.keys(row).length===2&&own(row,'op')&&own(row,'args')&&Array.isArray(row.args),'invalid storage request envelope')
  const {op,args}=row
  let result
  if(op==='read'&&!args.length){result=await storage.read();jsonValue(result);snapshot(result)}
  else if(op==='commit'&&args.length===2){
    snapshot(args[0]);snapshot(args[1],true)
    result=await storage.commit(...args)
    check(result===true||result===false,'storage did not confirm CAS result')
  }else throw Error('invalid storage operation')
  const output=Buffer.from(JSON.stringify({result})+'\n','utf8')
  check(output.byteLength<=STORAGE_LIMIT,'storage reply exceeds 8 MiB')
  return output
}

// Writable.write's boolean is backpressure, not a short-write indicator.
// Wait for the write completion callback; an error/close is not a CAS false.
function writeFrame(stdout,output){
  return new Promise((resolve,reject)=>{
    let done=false
    const cleanup=()=>{stdout.off?.('error',failed);stdout.off?.('close',closed)}
    function finish(error){
      if(done)return;done=true
      if(error){reject(error);setImmediate(cleanup)} // the stream may emit error after its callback
      else{cleanup();resolve()}
    }
    const failed=error=>finish(error),closed=()=>finish(Error('storage reply closed'))
    try{
      stdout.once?.('error',failed);stdout.once?.('close',closed)
      stdout.write(output,error=>finish(error))
    }catch(error){finish(error)}
  })
}

/** Read one complete bounded frame and EOF before any application callback. */
export async function serveExecutableStorage(storage){
  const {stdin=process.stdin,stdout=process.stdout}=storage
  let size=0
  const chunks=[]
  for await(const chunk of stdin){
    check(chunk instanceof Uint8Array,'expected storage request bytes')
    size+=chunk.byteLength
    check(size<=STORAGE_LIMIT,'storage request exceeds 8 MiB')
    chunks.push(Buffer.from(chunk))
  }
  const output=await handleStorageFrame(Buffer.concat(chunks,size),storage)
  await writeFrame(stdout,output)
}
