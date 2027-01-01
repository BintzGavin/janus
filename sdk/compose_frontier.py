"""Read-only Pareto analysis of metrics already stored in a verified review."""
if __package__:
    from .compose_model import require,digest
else:
    from compose_model import require,digest
def frontier(bundle,id,objectives):
    require(type(objectives)is dict and 1<=len(objectives)<=8 and all(v in ('min','max') for v in objectives.values()),'expected 1–8 min/max objectives')
    rows=[]
    for index,v in enumerate(bundle['variants']):
        scores=v['scores']
        require(all(type(scores.get(k))is int for k in objectives),'objective missing or not integer in saved metrics')
        adoptable=bool(scores['ok'] and v['patch'])
        rows.append(dict(index=index,strategy='+'.join(v['path'])or 'current',metrics={k:scores[k]for k in objectives},
                         considered=scores['ok'] if index==0 else adoptable,adoptable=adoptable))
    def better(a,b,k):
        av,bv=a['metrics'][k],b['metrics'][k]
        return av<bv if objectives[k]=='min'else av>bv
    def dominates(a,b):
        return all(not better(b,a,k)for k in objectives) and any(better(a,b,k)for k in objectives)
    candidates=[r for r in rows if r['considered']]
    for r in rows:
        witness=next((c['index']for c in candidates if dominates(c,r)),None) if r['considered'] else None
        r.update(status='excluded' if not r['considered'] else 'dominated' if witness is not None else 'frontier',dominatedBy=witness)
    return dict(id=id,pin=digest(bundle),revision=bundle['revision'],objectives=objectives,
                frontier=[r['index']for r in rows if r['status']=='frontier'],rows=rows)
