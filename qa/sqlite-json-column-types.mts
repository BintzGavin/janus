import {sqliteJSONColumnStore,asyncDocumentSession,type AsyncDocumentStorage} from '../sdk/janus_compose.mjs'
import type {SQLiteDocumentConnection} from '../sdk/janus.mjs'
interface State{revision:number;work:{limit:number}}
declare const db:SQLiteDocumentConnection
const good=sqliteJSONColumnStore<State>(db,{resource:'west',table:'configuration',column:'config_json',keys:{tenant:'west',id:7}})
const typed:AsyncDocumentStorage<State>=good
async function test(){const p=await good.read();const raw:string=p.projectionIdentity;const pin:string=p.mappingFingerprint;const s=await asyncDocumentSession(typed,{owner:'original'});s.close();return [raw,pin]}
if(false){
 // @ts-expect-error invalid business key type
 sqliteJSONColumnStore(db,{resource:'west',table:'configuration',column:'config_json',keys:{id:true}})
 // @ts-expect-error required existing JSON column
 sqliteJSONColumnStore(db,{resource:'west',table:'configuration',keys:{id:7}})
}
void test
