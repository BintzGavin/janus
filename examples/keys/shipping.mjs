import {pathToFileURL} from 'node:url'
import {resolve} from 'node:path'
import {shipping,seed} from './apps.mjs'
const root=pathToFileURL(resolve(process.argv[2])+'/')
const {keys}=await import(new URL('keys/index.mjs',root))
const {client}=await import(new URL('janus.mjs',root))
const {ClassicLevel,bindLevel,listen}=keys(process.argv[3])
import {mkdtemp,rm} from 'node:fs/promises'
import {createInterface} from 'node:readline/promises'
const dir=await mkdtemp('/tmp/keys-'),socket=dir+'/app.sock'
const db=new ClassicLevel(dir+'/goods',{valueEncoding:'json',errorIfExists:true})
await db.open()
await seed(db,shipping)
const p=await bindLevel(db,shipping,{contract:shipping.contract,create:true})
const server=await listen(socket,p)
const c=await client({schema:'janus.target/1',socket,owner:p.owner})
const ui=createInterface({input:process.stdin,output:process.stdout})
try{
  const first=await c.review(shipping.choices,'cents','min')
  console.table(first.quotes.map(({effect,...q})=>q))
  await p.update(shipping.edit)
  const r=await c.resume()
  console.log('A counter sale took six north units. Repriced at revision',r.revision)
  console.table(r.quotes.map(({effect,...q})=>q))
  const answer=await ui.question('Select an eligible index or press Enter to stop. ')
  if(/^\d+$/.test(answer)){
    const key='ship-47'
    await c.approveKeyed(r.id,Number(answer),key)
    console.log('Saved',await c.recover(r.id,'adopt',key))
    if(await ui.question('Type undo to put the shipment back. ')==='undo'){
      await c.undoKeyed(r.id,'withdraw-47',key)
      console.log('Restored',await c.state())
    }
  }
}finally{ui.close();await c.close();await server.close();await p.close();await db.close();await rm(dir,{recursive:true})}
