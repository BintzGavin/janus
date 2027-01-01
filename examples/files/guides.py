"""Native Python implementation of the field-guide manifest policy."""

def view(s):
    return {k:s[k] for k in ('revision','capacity','files','queue')}

def quote(s,x):
    order=x['order']
    if order not in ('usage','density','small'):raise ValueError('unknown ordering')
    # Match the exact cross-multiplication ordering used by the Node app.
    from functools import cmp_to_key
    def compare(a,b):
        if order=='usage':return b['use']-a['use']
        if order=='density':return b['use']*a['size']-a['use']*b['size']
        return a['size']-b['size']
    remaining=s['capacity'];uses=0;zones=set();steps=[]
    for f in sorted(s['files'],key=cmp_to_key(compare)):
        if f['size']>remaining:continue
        steps.append(f['id']);remaining-=f['size'];uses+=f['use'];zones.add(f['zone'])
    return dict(ok=bool(steps),score=uses+4*len(zones),steps=steps,remaining=remaining)

def apply(s,x):
    q=quote(s,x)
    if not q['ok']:raise ValueError('no guides fit')
    s['revision']+=1;s['queue'].append(dict(batch=str(s['revision']),files=q['steps']))

def undo(s):
    if not s['queue'] or s['queue'][-1]['batch']!=str(s['revision']):raise ValueError('not current')
    s['queue'].pop();s['revision']+=1
