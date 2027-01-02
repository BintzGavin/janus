import type {AsyncDocumentStorage,DocumentPair,DocumentState,RevisionState} from './janus_compose.mjs'
export const STORAGE_LIMIT:8388608
export function handleStorageFrame<S extends RevisionState=DocumentState,R extends DocumentPair<S>=DocumentPair<S>>(frame:Uint8Array,storage:AsyncDocumentStorage<S,R>):Promise<Uint8Array>
export interface IndexedDocumentPair<S extends RevisionState> extends DocumentPair<S>{resource:{database:string;store:string;key:string|number}}
/** Existing caller-owned IndexedDB connection; one existing simple-key JSON record. */
export function indexedDBDocumentStore<S extends RevisionState=DocumentState>(db:IDBDatabase,options:{store:string;key:string|number}):AsyncDocumentStorage<S,IndexedDocumentPair<S>>
