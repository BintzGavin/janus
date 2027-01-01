/** Supported typed client surface. Await calls for either local or service targets.
 * Generics describe application payloads and provide no runtime validation. */
export type Target={schema:'janus.target/1',owner:string} &
 ({project:string,socket?:never}|{socket:string,project?:never})
export type Order='min'|'max'
export type Data=Record<string,unknown>
export interface Card {
 id:string; prior:string|null; revision:number; index:number|null; receipt:string|null
 metric:string; order:Order; winner:number|null
}
export type History=Card & {status:'prepared'|'adopted'|'reversed'|'archived',
 superseded:boolean,displayStatus:string,value:number|null}
export type Review<Q>=Card & {status:'prepared'|'adopted'|'reversed',
 changed:boolean,quotes:Q[],delta:null|{previousWinner:number|null,byIndex:Data[]}}
export interface Receipt<I,Q,S> {
 id:string; key:string; base:number; state:S; parent:string|null; input:I|null; quote:Q|null
}
export type Detail<I,Q,S>=Review<Q> & {owner:string,inputs:I[],before:S,
 requests?:{adopt?:string,undo?:string},adopt:Receipt<I,Q,S>|null,undo:Receipt<I,Q,S>|null}
export type Archive=Card & {status:'archived',owner:string,archive:Data,inputs:Data[],quotes:Data[],before:Data}
type Result<T>=T|Promise<T>
export interface Session<I,Q,S> {
 readonly owner:string
 state():Result<S>
 history():Result<History[]>
 review(inputs:I[],metric:keyof Q & string,order?:Order):Result<Review<Q>>
 inspect(id:string):Result<Detail<I,Q,S>|Archive>
 resume():Result<Review<Q>>
 approve(id:string,index:number):Result<Review<Q>>
 approveKeyed(id:string,index:number,key:string):Result<Review<Q>>
 undo(id:string):Result<Review<Q>>
 undoKeyed(id:string,key:string,parentKey:string):Result<Review<Q>>
 close():Result<void>
}
export interface Client<I,Q,S> extends Session<I,Q,S> {
 recover(id:string,operation:'adopt'|'undo',key:string):Promise<Receipt<I,Q,S>>
}
export const protocol:'janus.local/1', version:'0.2.0-rc.16'
export function client<I extends object=Data,Q extends object=Data,S extends object=Data>(target:Target|string):Promise<Client<I,Q,S>>
export function attach<I=Data,Q=Data,S=Data>(socket:string,owner:string,options?:{timeoutMs?:number}):Promise<Session<I,Q,S>>
export function openSession<I=Data,Q=Data,S=Data>(project:string):Promise<Session<I,Q,S>>
export function open<I=Data,Q=Data,S=Data>(project:string):Promise<Session<I,Q,S>>
export function history(project:string):Promise<History[]>
export function register(project:string,spec:string,seed:string):{owner:string}
export function migrate(project:string,adapter:string):unknown
export function importRecheck(source:string,dest:string,spec:string):unknown
export function listen(socket:string,provider:object):Promise<{close():Promise<void>}>
export interface LocalProvider<I,Q,S> extends Session<I,Q,S> {
 recover(id:string,operation:'adopt'|'undo',key:string):Receipt<I,Q,S>
 update(fn:(draft:Data)=>void):S
}
export function memoryProvider(initial:object,app:object,options?:object):LocalProvider<Data,Data,Data>
export function documentProvider(storage:object,app:object,options:{contract:string;create?:boolean;gate?:string;clock?:string}):ReturnType<typeof memoryProvider>
export function bindJson(path:string,app:object,options:{contract:string;create?:boolean;gate?:string;clock?:string}):Promise<ReturnType<typeof memoryProvider>>


export interface SQLiteDocumentConnection {
 readonly isTransaction:boolean
 exec(sql:string):void
 prepare(sql:string):{
  all(...values:string[]):Record<string,unknown>[]
  run(...values:string[]):{changes:number|bigint}
 }
}
export function bindSqliteDocument(db:SQLiteDocumentConnection,app:object,
  options:{table:string;id:string;contract:string;create?:boolean;gate?:string;clock?:string}):Promise<ReturnType<typeof memoryProvider>>
