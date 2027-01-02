import {sqliteJSONDocumentProjectionStore,asyncDocumentSession,type JSONDocumentValue,type AsyncDocumentStorage} from '../sdk/janus_compose.mjs'
import type {SQLiteDocumentConnection} from '../sdk/janus.mjs'
declare const db:SQLiteDocumentConnection
const col=(column:string)=>({table:'policy',keys:{site:'west',id:7},column})
const store=sqliteJSONDocumentProjectionStore(db,{resource:'route',group:'change',revision:col('rev'),documents:{route:col('route'),limit:col('limit')}})
const typed:AsyncDocumentStorage<{revision:number;change:{route:JSONDocumentValue;limit:JSONDocumentValue}}>=store
async function test(){const old=await store.read();const raw:string=old.projectionIdentity;const route:JSONDocumentValue=old.state.change.route;const c=await asyncDocumentSession(typed,{owner:'original'});c.close();return [raw,route]}
if(false){
 // @ts-expect-error absent document
 void store.read().then(p=>p.state.change.unknown)
 // @ts-expect-error invalid business key
 sqliteJSONDocumentProjectionStore(db,{resource:'route',group:'change',revision:{...col('rev'),keys:{site:true}},documents:{route:col('route'),limit:col('limit')}})
 // @ts-expect-error missing external revision
 sqliteJSONDocumentProjectionStore(db,{resource:'route',group:'change',documents:{route:col('route'),limit:col('limit')}})
}
void test
