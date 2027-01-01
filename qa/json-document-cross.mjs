import {bindJson} from '../sdk/janus.mjs'
import * as app from '../examples/files/guides.mjs'
const [file,op,...args]=process.argv.slice(2)
const s=await bindJson(file,app,{contract:'field-guides/1',create:op==='init'})
const output=op==='init'?{owner:s.owner,state:s.state()}:s[op](...args.map(x=>JSON.parse(x)))
if(op==='approveKeyed'&&args.includes('"lost-node"'))process.exit(17)
console.log(JSON.stringify(output));s.close()
