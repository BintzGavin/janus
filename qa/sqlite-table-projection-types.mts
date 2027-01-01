import {sqliteTableProjectionStore,asyncDocumentSession} from '@swirlcreative/janus/compose'
import type {SQLiteDocumentConnection} from '@swirlcreative/janus'
declare const db:SQLiteDocumentConnection
const store=sqliteTableProjectionStore(db,{resource:'warehouse-west',revision:{table:'warehouses',keyColumn:'id',key:'west',column:'rev'},collections:{inventory:{table:'bins',scopeColumn:'warehouse',scopeValue:'west',keyColumn:'sku',fields:['sku','available','reserved'],writable:['reserved']},context:{table:'techs',scopeColumn:'warehouse',scopeValue:'west',keyColumn:'id',fields:['id','capacity'],writable:[]}}})
const state=(await store.read()).state
const stock: string|number|null=state.inventory[0].available
const cap:string|number|null=state.context[0].capacity
const s=await asyncDocumentSession(store,{create:true})
void s;void stock;void cap
// @ts-expect-error unknown projected field
state.inventory[0].missing
// @ts-expect-error unknown collection
state.other
