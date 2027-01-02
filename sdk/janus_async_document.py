"""Awaitable application-owned document storage; existing synchronous policy engine."""
from copy import deepcopy
import os
if __package__:
    from .janus_document import DocumentProvider,check
else:
    from janus_document import DocumentProvider,check

class CommitUncertain(RuntimeError):
    """The application may have committed; recover against the original owner."""
    def __init__(self,owner):
        super().__init__('document commit outcome uncertain; reopen and inspect the original owner before another decision')
        self.owner=owner

class _Stage:
    # Retain the adapter's extra token in prior, not in the detached engine.
    def __init__(self,pair):
        check(type(pair)is dict and type(pair.get('state'))is dict,'invalid application document')
        self.pair=deepcopy({k:pair[k] for k in ('state','meta') if k in pair})
        # Private detached engine only. Final staged replacement is still
        # deep-copied before the exact original application CAS.
        self.borrow_reviews=os.environ.get('JANUS_EXPERIMENTAL_STAGED_JOURNAL_COW')=='1'
        self.next=None
    def read(self):return dict(self.pair) if self.borrow_reviews else deepcopy(self.pair)
    def commit(self,prior,next):
        check(self.next is None and prior==self.pair,'invalid staged replacement')
        self.next=deepcopy(next)
        return True

class AsyncDocumentProvider:
    """One outstanding operation. Does not own or close application storage."""
    def __init__(self,storage,app,options):
        self._storage,self._app,self._options=storage,app,options
        self._owner=None
        self._busy=self._closed=self._uncertain=False
    @property
    def owner(self):return self._owner
    def close(self):
        check(not self._busy,'document busy')
        self._closed=True
    async def __aenter__(self):
        check(not self._closed,'document closed')
        return self
    async def __aexit__(self,*exc):self.close()
    async def _save(self,prior,next):
        try:committed=await self._storage.commit(prior,next)
        except BaseException as exc:
            self._uncertain=True
            if not isinstance(exc,Exception):
                # Preserve cancellation while quarantining writes on this handle.
                exc.owner=self._owner
                raise
            raise CommitUncertain(self._owner) from exc
        if committed is not True and committed is not False:
            self._uncertain=True
            raise CommitUncertain(self._owner)
        check(committed is True,'document changed; reopen and inspect before another decision')
    def _engine(self,stage,create=False):
        if not create:
            meta=stage.pair.get('meta')
            check(type(meta)is dict and meta.get('owner')==self._owner,'different document owner')
        return DocumentProvider(stage,self._app,create=create,_staged_journal=stage.borrow_reviews,**self._options)
    async def _run(self,write,fn):
        check(not self._closed and not self._busy,'document closed or busy')
        check(not write or not self._uncertain,'document commit outcome uncertain; reopen and inspect the original owner before another decision')
        self._busy=True
        try:
            prior=await self._storage.read()
            stage=_Stage(prior)
            with self._engine(stage) as engine:value=fn(engine)
            if stage.next is not None:
                check(write,'unexpected write from read-only operation')
                await self._save(prior,stage.next)
            return value
        finally:self._busy=False
    async def state(self):return await self._run(False,lambda p:p.state())
    async def history(self):return await self._run(False,lambda p:p.history())
    async def inspect(self,id):return await self._run(False,lambda p:p.inspect(id))
    async def recover(self,id,action,key):return await self._run(False,lambda p:p.recover(id,action,key))
    async def review(self,inputs,metric,order='max'):
        choices=deepcopy(inputs)
        return await self._run(True,lambda p:p.review(choices,metric,order))
    async def update(self,edit):return await self._run(True,lambda p:p.update(edit))
    async def approve_receipt_keyed(self,id,index,key):
        return await self._run(True,lambda p:p._request('approveKeyed',id,index,key,_receipt=True))
    async def undo_receipt_keyed(self,id,key,parent):
        return await self._run(True,lambda p:p._request('undoKeyed',id,key,parent,_receipt=True))

async def async_document_provider(storage,app,*,contract,create=False,owner=None,clock='revision',gate='ok'):
    """Enroll once or reopen an explicitly pinned existing owner."""
    check(type(create)is bool and (owner is None if create else type(owner)is str and bool(owner)),
          'enroll or supply original owner')
    check(all(callable(getattr(storage,n,None)) for n in ('read','commit')),'expected async document storage')
    p=AsyncDocumentProvider(storage,app,dict(contract=contract,clock=clock,gate=gate))
    prior=await storage.read();stage=_Stage(prior)
    p._owner=owner
    with p._engine(stage,create=create) as engine:p._owner=engine.owner
    if create:
        check(stage.next is not None,'missing enrollment')
        await p._save(prior,stage.next)
    return p
