import assert from 'node:assert/strict'
import {Readable,Writable} from 'node:stream'
import {handleStorageFrame,serveExecutableStorage} from '../sdk/janus_compose.mjs'
import {STORAGE_LIMIT as LIMIT} from '../sdk/janus_storage_wire.mjs'
const frame=(op,args)=>Buffer.from(JSON.stringify({op,args})+'\n')
const prior={state:{revision:0,label:'café 東京'},opaque:{token:'id',fraction:1.25}}
const next={state:{revision:1},meta:{owner:'original'},opaque:{token:'id'}}
let calls=[]
const storage={
  async read(){assert.equal(this,storage);calls.push('read');return prior},
  async commit(p,n){assert.equal(this,storage);calls.push(['commit',p,n]);return JSON.stringify(p)===JSON.stringify(prior)&&JSON.stringify(n)===JSON.stringify(next)}
}
assert.deepEqual(JSON.parse(await handleStorageFrame(frame('read',[]),storage)),{result:prior})
assert.equal((await handleStorageFrame(frame('commit',[prior,next]),storage)).toString(),'{"result":true}\n')
assert.deepEqual(calls[1],['commit',prior,next])
assert.equal((await handleStorageFrame(frame('commit',[{state:{}},next]),storage)).toString(),'{"result":false}\n')
const malformed=[
 '{"op":"read","args":[]}','{"op":"read","args":[]}\r\n','{"op":"read","args":[]}\n{}\n','{"op":"read","args":[]}\n ',
 '\ufeff{"op":"read","args":[]}\n',Buffer.from([0xff,10]),
 '{"op":"read","op":"commit","args":[]}\n','{"op":"read","\\u006f\\u0070":"read","args":[]}\n',
 '{"op":"read","args":[],"extra":0}\n','{"op":"run","args":[]}\n','{"op":"read","args":{}}\n','{"op":"read","args":[0]}\n','{"op":"commit","args":[]}\n',
 '{"op":"commit","args":[{},{}]}\n','{"op":"commit","args":[{"state":{}},{"state":{}}]}\n','{"op":"commit","args":[{"state":{},"meta":null},{"state":{},"meta":{}}]}\n',
 '{"op":"commit","args":[{"state":{"x":0,"x":1}},{"state":{},"meta":{}}]}\n',
 '{"op":"commit","args":[{"state":{"nested":[{"x":0,"\\u0078":1}]}},{"state":{},"meta":{}}]}\n',
 '{"op":"commit","args":[{"state":{"\\ud83d\\ude00":1,"😀":2}},{"state":{},"meta":{}}]}\n',
 '{"op":"commit","args":[{"state":{"x":NaN}},{"state":{},"meta":{}}]}\n',
 '{"op":"commit","args":[{"state":{"x":1e999}},{"state":{},"meta":{}}]}\n',
 '{"op":"commit","args":[{"state":{"x":9007199254740992}},{"state":{},"meta":{}}]}\n',
 '{"op":"commit","args":[{"state":{"x":9007199254740992.0}},{"state":{},"meta":{}}]}\n',
 '{"op":"commit","args":[{"state":{"x":9.007199254740992e15}},{"state":{},"meta":{}}]}\n',
 '{"op":"commit","args":[{"state":{"x":-9007199254740993}},{"state":{},"meta":{}}]}\n',
 '{"op":"commit","args":[{"state":{"x":"\\ud800"}},{"state":{},"meta":{}}]}\n',
 '{"op":"commit","args":[{"state":{"\\udc00":0}},{"state":{},"meta":{}}]}\n',
 Buffer.alloc(LIMIT+1,120),Buffer.alloc(0)
]
// Negative zero (including decimal/exponent/underflow spellings) cannot
// survive JS JSON.stringify. Reject it before either callback can run.
for(const token of ['-0','-0.0','-0e0','-1e-999']){
 malformed.push('{"op":"commit","args":[{"state":{},"opaque":{"token":'+token+'}},{"state":{},"meta":{}}]}\n')
}
let before=calls.length
for(const x of malformed)await assert.rejects(handleStorageFrame(Buffer.from(x),storage))
await assert.rejects(handleStorageFrame('{"op":"read","args":[]}\n',storage))
assert.equal(calls.length,before)
const unusual=Buffer.from('{"op":"commit","args":[{"state":{"__proto__":1,"東京":"😀","fraction":1.25,"safe":9007199254740991.0}},{"state":{},"meta":{}}]}\n')
assert.equal((await handleStorageFrame(unusual,{read:()=>null,commit(p,n){assert.equal(p.state['__proto__'],1);assert.equal(Object.getPrototypeOf(p.state),Object.prototype);assert.equal(p.state['東京'],'😀');assert.equal(p.state.fraction,1.25);assert.equal(p.state.safe,Number.MAX_SAFE_INTEGER);return true}})).toString(),'{"result":true}\n')
const min=Buffer.from('{"op":"read","args":[]}'),exact=Buffer.concat([min,Buffer.alloc(LIMIT-min.length-1,32),Buffer.from('\n')])
assert.equal(exact.length,LIMIT);assert.deepEqual(JSON.parse(await handleStorageFrame(exact,storage)),{result:prior})
const outPrefix=Buffer.byteLength('{"result":{"state":{"x":""}}}\n')
const huge=await handleStorageFrame(frame('read',[]),{read:()=>({state:{x:'x'.repeat(LIMIT-outPrefix)}}),commit:()=>false});assert.equal(huge.length,LIMIT)
const cyclic={};cyclic.self=cyclic
const accessor={};Object.defineProperty(accessor,'x',{enumerable:true,get(){throw Error('must not execute accessor')}})
const hidden={x:0};Object.defineProperty(hidden,'toJSON',{value:()=>({x:1})})
const sym={x:0,[Symbol()]:1}
const invalid=[null,{}, {state:[]},{state:{},meta:null},{state:{},meta:undefined},
 {state:{x:NaN}},{state:{x:Infinity}},{state:{x:2**53}},{state:{x:'\ud800'}},{state:{['\udc00']:1}},
 {state:{x:'x'.repeat(LIMIT)}},{state:{x:undefined}},{state:{x:1n}},{state:{x:new Date()}},
 {state:{x:[,1]}},{state:{x:Object.assign([],{extra:1})}},{state:cyclic},{state:accessor},{state:hidden},{state:sym}]
for(const x of invalid)await assert.rejects(handleStorageFrame(frame('read',[]),{read:()=>x,commit:()=>false}),e=>!String(e).includes('must not execute accessor'))
for(const x of [1,0,null,'true',{},[],undefined])await assert.rejects(handleStorageFrame(frame('commit',[prior,next]),{read:()=>prior,commit:()=>x}))
// A sign-sensitive opaque CAS token is unchanged in the app, but would
// become +0 on a read reply and falsely conflict. Refuse the read instead.
const signedPrior={state:{},opaque:{token:-0}}
let signedCommits=0,signedReads=0,signedBytes=0
const signedStore={
 read(){signedReads++;return signedPrior},
 commit(p){signedCommits++;return Object.is(p.opaque.token,signedPrior.opaque.token)}
}
assert.equal(Object.is(JSON.parse(JSON.stringify(signedPrior)).opaque.token,signedPrior.opaque.token),false)
await assert.rejects(serveExecutableStorage({...signedStore,stdin:Readable.from([frame('read',[])]),stdout:new Writable({write(chunk,_,done){signedBytes+=chunk.length;done()}})}),/unsafe storage JSON number/)
assert.equal(signedReads,1);assert.equal(signedCommits,0);assert.equal(signedBytes,0)
assert.equal(Object.is(signedPrior.opaque.token,-0),true)
// Ordinary positive zero and string identities remain portable.
const stringToken={state:{zero:0},opaque:{token:'-0'}}
assert.deepEqual(JSON.parse(await handleStorageFrame(frame('read',[]),{read:()=>stringToken,commit:()=>false})),{result:stringToken})
// EOF is required, not merely receiving the LF.
let release,entered=false
async function* delayed(){yield frame('read',[]);await new Promise(r=>release=r)}
let captured=Buffer.alloc(0),flushed=false
const out=new Writable({highWaterMark:1,write(chunk,_,done){captured=Buffer.concat([captured,chunk]);setTimeout(()=>{flushed=true;done()},10)}})
const pending=serveExecutableStorage({stdin:delayed(),stdout:out,read(){entered=true;return prior},commit:()=>false})
while(!release)await new Promise(r=>setImmediate(r))
assert.equal(entered,false);release();await pending
assert.equal(flushed,true);assert.deepEqual(JSON.parse(captured),{result:prior})
// Input malformed even when terminal LF and trailing data arrived in different chunks.
for(const chunks of [[frame('read',[]),Buffer.from('x')],[Buffer.alloc(LIMIT+1,120)],[],['string']]){
 let called=false,bytes=0
 const stdout=new Writable({write(chunk,_,done){bytes+=chunk.length;done()}})
 await assert.rejects(serveExecutableStorage({stdin:Readable.from(chunks),stdout,read(){called=true;return prior},commit:()=>false}))
 assert.equal(called,false);assert.equal(bytes,0)
}
async function* broken(){yield frame('read',[]);throw Error('input failed before EOF')}
let invoked=false
await assert.rejects(serveExecutableStorage({stdin:broken(),stdout:new Writable({write(_,__,done){done()}}),read(){invoked=true;return prior},commit:()=>false}),/input failed/)
assert.equal(invoked,false)
let bytes=0
await assert.rejects(serveExecutableStorage({stdin:Readable.from([frame('commit',[prior,next])]),stdout:new Writable({write(chunk,_,done){bytes+=chunk.length;done()}}),read:()=>prior,commit(){throw Error('app commit failed')}}),/app commit failed/)
assert.equal(bytes,0)
// A write may partly reach a pipe, then fail. Never fabricate a false ACK.
let published=false,prefix=''
await assert.rejects(serveExecutableStorage({stdin:Readable.from([frame('commit',[prior,next])]),stdout:new Writable({write(chunk,_,done){prefix=chunk.subarray(0,10).toString();done(Error('partial stream failure'))}}),read:()=>prior,commit(){published=true;return true}}),/partial stream failure/)
assert.equal(published,true);assert.equal(prefix,'{"result":');assert.notEqual(prefix,'{"result":false}\n')
console.log(malformed.length+1,'strict malformed no-callback requests; exact 8 MiB in/out, invalid output, EOF, backpressure, input errors and postcommit partial write/exception PASS')
