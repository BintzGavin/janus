"""Optional one-shot adapter for earlier native proposal readers. No commit method."""
import json,sys
from pathlib import Path
if __package__:
    from . import janus
else:
    import janus

def peek(project,owner,id,state,mode,body):
    req=json.loads(body)
    if mode!='oneshot'or req.get('action')!='preview' or Path(state)!=Path(project)/'app.db':
        raise ValueError('read-only SQLite decision')
    with janus.Project(project)as c:
        if c.owner!=owner:raise ValueError('wrong owner')
        h=c.inspect(id)
    i=req['params']['index']
    if type(i)is not int or not 0<=i<len(h['inputs']):raise ValueError('bad index')
    gate=json.loads((Path(project)/'identity.json').read_bytes())['spec']['gate']
    q=h['quotes'][i]
    if q[gate]is not True:raise ValueError('excluded')
    value=q[h['metric']]
    return dict(status=200,result=dict(decision=id,store=owner,base=h['revision'],index=i,
               input=h['inputs'][i],quote=q,score=value if h['order']=='min'else -value))

if __name__=='__main__':
    try:print(json.dumps(peek(*sys.argv[1:]),separators=(',',':')))
    except Exception as exc:raise SystemExit(str(exc))
