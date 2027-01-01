"""Compare native program edits, then commit exactly the chosen business delta."""
from pathlib import Path
if __package__:
    from .compose_sqlite import bind
else:
    from compose_sqlite import bind
if __package__:
    from .compose_frontier import frontier
else:
    from compose_frontier import frontier
if __package__:
    from .compose_model import freeze,evaluate,archive,load,replay,require,module,digest,quote,project,extend_frozen
else:
    from compose_model import freeze,evaluate,archive,load,replay,require,module,digest,quote,project,extend_frozen
class Session:
    """Borrow one idle application connection. Caller owns the connection and its revision."""
    def __init__(self,db,app,*,owner=None,create=False,backend='janus'):
        require(backend=='janus','choose a backend')
        require(create is True and owner is None or not create and owner,'supply the original owner')
        self.db=db;self.path=Path(app);self.app=module(self.path.read_text())
        self.api=bind(db,self.app.tables,create)
        self.owner=self.api.owner
        require(create or owner==self.owner,'different application owner')
    def close(self):self.api.close()
    def compare(self,files,*,pairs=True,routes=None,reuse=None,workers=None):
        frozen=freeze(self.db,self.path,files,pairs=pairs,routes=routes)
        reused=[]
        prior=self.evidence(reuse) if reuse else None
        execution={} if workers is not None else None
        b=evaluate(frozen,prior,reused,workers=1 if workers is None else workers,execution=execution)
        return self._record(b,reused,execution)
    async def compare_async(self,files,*,pairs=True,routes=None,reuse=None,timeout_s=30):
        """Detached evaluation is awaitable; capture and record remain on the owner thread."""
        if __package__:
            from .compose_async_eval import evaluate_async
        else:
            from compose_async_eval import evaluate_async
        frozen=freeze(self.db,self.path,files,pairs=pairs,routes=routes)
        prior=self.evidence(reuse) if reuse else None
        b,reused=await evaluate_async(frozen,prior,timeout_s=timeout_s)
        require(self.state()==project(b),'application changed, compare again')
        return self._record(b,reused,None)
    def _record(self,b,reused,execution):
        pin=archive(self.db,b)
        inputs=[dict(pin=pin,index=i)for i in range(len(b['variants']))]
        r=self.api.review(inputs,b['metric'],b['order'])
        return dict(id=r['id'],pin=pin,prior=r['prior'],revision=r['revision'],metric=r['metric'],
                    order=r['order'],maximum=b.get('maximum',{}),winner=r['winner'],quotes=r['quotes'],reused=reused,**(dict(extension=b['extension'])if 'extension'in b else {}),**(dict(execution=execution) if execution is not None else {}))
    def extend(self,id,index,suffixes,*,workers=None):
        parent=self.evidence(id)
        require(self.path.read_text()==parent['app'],'restore the original SQLite app module')
        require(self.state()==project(parent),'live state changed, compare again')
        frozen=extend_frozen(parent,id,index,suffixes)
        execution={} if workers is not None else None
        b=evaluate(frozen,workers=1 if workers is None else workers,execution=execution)
        require(digest(b['variants'][1])==digest(parent['variants'][index]),'saved candidate replay changed')
        return self._record(b,[],execution)
    def evidence(self,id,*,rerun=False):
        review=self.api.inspect(id)
        pin=review['inputs'][0]['pin']
        b=(replay if rerun else load)(self.db,pin)
        require(review['quotes']==[quote(v)for v in b['variants']],'review differs from evidence')
        return b
    def frontier(self,id,objectives):return frontier(self.evidence(id),id,objectives)
    def approve(self,id,index,key):
        require(type(index)is int and index>=0,"invalid branch index")
        self.api.approve_keyed(id,index,key)
        return self.api.recover(id,'adopt',key)
    def undo(self,id,key,parent):
        self.api.undo_keyed(id,key,parent)
        return self.api.recover(id,'undo',key)
    def inspect(self,id):return self.api.inspect(id)
    def recover(self,id,action,key):return self.api.recover(id,action,key)
    def history(self):return self.api.history()
    def state(self):return self.api.state()

# Optional detached multi-scenario API; existing Session and evaluator unchanged.
if __package__:
    from .compose_scenarios import compare_scenarios,scenario_plan_pin
else:
    from compose_scenarios import compare_scenarios,scenario_plan_pin
