import type {Target,Receipt,Data} from './janus.mjs';
export type RegisteredTarget=Extract<Target,{project:string}>;
export type Intent={id:string;owner:string;review_id:string;action:'adopt'|'undo';key:string;phase:'staged'|'uncertain'|'confirmed';target:RegisteredTarget;index:number|null;parent_key:string|null;parent_receipt:string|null;receipt:Receipt<Data,Data,Data>|null};
/** Structural declaration for Node DatabaseSync only; other implementations are not supported. */
export interface JournalConnection {readonly isOpen:boolean;readonly isTransaction:boolean;exec(sql:string):void;prepare(sql:string):unknown}
export class DecisionJournal {constructor(db:JournalConnection,options?:{create?:boolean});get(id:string):Intent;list():Intent[];recordAdoption(target:RegisteredTarget,review:string,index:number,options?:{key?:string}):Intent;recordUndo(id:string,options?:{key?:string}):Intent;dispatch(id:string):Promise<Intent>;reconcile(id:string):Promise<Intent>}
