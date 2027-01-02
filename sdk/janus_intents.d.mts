import type {Target,Receipt,Data} from './janus.mjs';
import type {ComposeInspection,RevisionState,WritableField} from './janus_compose.mjs';
export type RegisteredTarget=Extract<Target,{project:string}>;
export type ComposeIntentTarget={schema:'janus.compose-intent/1';owner:string;resource:string;pin:string};
export type IntentTarget=RegisteredTarget|ComposeIntentTarget;
export type Intent<T extends IntentTarget=IntentTarget>={id:string;owner:string;review_id:string;action:'adopt'|'undo';key:string;phase:'staged'|'uncertain'|'confirmed';target:T;index:number|null;parent_key:string|null;parent_receipt:string|null;receipt:Receipt<Data,Data,Data>|null};
/** Structural declaration for Node DatabaseSync only; other implementations are not supported. */
export interface JournalConnection {readonly isOpen:boolean;readonly isTransaction:boolean;exec(sql:string):void;prepare(sql:string):unknown}
/** Existing caller-opened Compose session; journal does not own its lifecycle. */
export interface BorrowedComposeSession {readonly owner:string;inspect(id:string):Promise<unknown>;approve(id:string,index:number,key:string):Promise<unknown>;undo(id:string,key:string,parentKey:string):Promise<unknown>;recover(id:string,action:'adopt'|'undo',key:string):Promise<unknown>}
export class DecisionJournal {constructor(db:JournalConnection,options?:{create?:boolean});get(id:string):Intent;list():Intent[];recordAdoption(target:RegisteredTarget,review:string,index:number,options?:{key?:string}):Intent<RegisteredTarget>;recordComposeAdoption<S extends RevisionState,K extends string,W extends WritableField<S>>(resource:string,review:ComposeInspection<S,K,W>,index:number,options?:{key?:string}):Intent<ComposeIntentTarget>;recordUndo(id:string,options?:{key?:string}):Intent;dispatch(id:string):Promise<Intent<RegisteredTarget>>;reconcile(id:string):Promise<Intent<RegisteredTarget>>;dispatchCompose(id:string,resource:string,session:BorrowedComposeSession):Promise<Intent<ComposeIntentTarget>>;reconcileCompose(id:string,resource:string,session:BorrowedComposeSession):Promise<Intent<ComposeIntentTarget>>}
