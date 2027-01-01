"""Awaitable client for an existing Node Compose JSON decision, no policy execution."""
if __package__:
    from .compose_document_client import _Application,check
    from .janus_async_document import async_document_provider
else:
    from compose_document_client import _Application,check
    from janus_async_document import async_document_provider

class AsyncComposeDocumentClient:
    """One original owner, one outstanding operation; borrow application storage."""
    def __init__(self,api,app):self._api,self._app=api,app
    @property
    def owner(self):return self._api.owner
    def close(self):self._api.close()
    async def __aenter__(self):
        await self._api.__aenter__();return self
    async def __aexit__(self,*exc):self.close()
    def _inspect(self,engine,id):
        r=engine.inspect(id);b,pin=self._app.prepare(r)
        return {**r,'pin':pin,'bundle':b}
    async def state(self):return await self._api.state()
    async def history(self):
        return await self._api._run(False,lambda p:p._request('history',_history_check=self._app.prepare))
    async def inspect(self,id):
        return await self._api._run(False,lambda p:self._inspect(p,id))
    async def evidence(self,id):return (await self.inspect(id))['bundle']
    async def recover(self,id,action,key):
        h=await self.inspect(id)
        check(action in ('adopt','undo')and type(key)is str and key and h['owner']==self.owner and h['id']==id and h.get('requests',{}).get(action)==key and h.get(action),'no matching confirmed receipt')
        if action=='undo':check(h['undo']['parent']==h['adopt']['id'],'wrong parent')
        return h[action]
    async def approve(self,id,index,key):
        def apply(p):
            self._inspect(p,id)
            return p._request('approveKeyed',id,index,key,_receipt=True)
        return await self._api._run(True,apply)
    async def undo(self,id,key,parent):
        def reverse(p):
            self._inspect(p,id)
            return p._request('undoKeyed',id,key,parent,_receipt=True)
        return await self._api._run(True,reverse)

async def async_compose_document_client(storage,*,owner):
    """Open existing explicitly pinned owner and native journal; never enroll."""
    check(type(owner)is str and owner,'supply the original owner')
    app=_Application()
    api=await async_document_provider(storage,app,contract='compose.json/1',owner=owner,gate='eligible')
    return AsyncComposeDocumentClient(api,app)
