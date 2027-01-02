import {sqliteTableProjectionStore,asyncDocumentSession} from '@swirlcreative/janus/compose'
import type {SQLiteDocumentConnection} from '@swirlcreative/janus'
declare const db:SQLiteDocumentConnection
const revision={table:'revisions',keyColumn:'id',key:'transfer',column:'rev'} as const
const col=(scopeValue:string)=>({table:'inventory',scopeColumn:'site',scopeValue,keyColumn:'sku',fields:['sku','qty','kind'],writable:['qty']} as const)
const collections={west:col('west'),east:col('east')}
const grouped=sqliteTableProjectionStore(db,{resource:'transfer',revision,collections,groups:{transfer:['west','east']},partitionedTables:['inventory']})
const state=(await grouped.read()).state
const quantity:string|number|null=state.transfer.west[0].qty;void quantity
const session=await asyncDocumentSession(grouped,{create:true});void session
// @ts-expect-error grouped fields cannot be directly addressed
state.west
// @ts-expect-error unknown projected value
state.transfer.west[0].unknown
const flat=sqliteTableProjectionStore(db,{resource:'transfer',revision,collections,partitionedTables:['inventory']})
const flatState=(await flat.read()).state;void flatState.east[0].sku
// @ts-expect-error partition table name must be a string
sqliteTableProjectionStore(db,{resource:'transfer',revision,collections,partitionedTables:[12]})
