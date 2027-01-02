"""Logical grouped draft over an existing trusted document CAS."""
from copy import deepcopy
import re
if __package__:
    from .janus_codec import _check as check,_hash as digest,_raw as raw
else:
    from janus_codec import _check as check,_hash as digest,_raw as raw

class _Mapping:
    def __init__(self,storage,*,group,fields):
        check(callable(getattr(storage,'read',None))and callable(getattr(storage,'commit',None)),'expected document storage')
        check(type(group)is str and re.fullmatch('[A-Za-z][A-Za-z0-9_]*',group)and group!='revision'and
              type(fields)in (list,tuple)and 2<=len(fields)<=64 and
              all(type(f)is str and re.fullmatch('[ -~]+',f)and f not in (group,'revision','_janus')for f in fields)and
              len(set(fields))==len(fields),'invalid document group')
        self.storage=storage;self.group=group;self.fields=tuple(sorted(fields));self.token=object()
        self.prefix='grouped.document/1:'+digest(dict(group=group,fields=list(self.fields)))+':'
    def _project(self,p):
        g,names=self.group,self.fields
        check(type(p)is dict and type(p.get('state'))is dict and g not in p['state']and all(f in p['state']for f in names),'document group missing or collides')
        source=p['state'];raw(source)
        state=deepcopy({**{k:v for k,v in source.items()if k not in names},g:{k:source[k]for k in names}})
        raw(state);out=dict(state=state)
        if 'meta'in p:
            meta=deepcopy(p['meta'])
            check(type(meta)is dict and type(meta.get('spec'))is dict and type(meta['spec'].get('contract'))is str and
                  meta['spec']['contract'].startswith(self.prefix)and len(meta['spec']['contract'])>len(self.prefix),'different document group mapping')
            meta['spec']['contract']=meta['spec']['contract'][len(self.prefix):];out['meta']=meta
        return out
    def project(self,p):
        out=self._project(p);out['_grouped_prior']=(self.token,p);return out
    def flatten(self,prior,next):
        token,p=prior.get('_grouped_prior',(None,None))
        check(token is self.token and raw(prior['state'])==raw(self._project(p)['state']),'invalid grouped document prior')
        g,names=self.group,self.fields
        check(type(next)is dict and type(next.get('state'))is dict and type(next["state"].get(g))is dict and dictand_group(next['state'],g,names),'group must contain exactly its mapped fields')
        state={**{k:v for k,v in next['state'].items()if k!=g},**next['state'][g]};raw(state)
        meta=deepcopy(next.get('meta'));check(type(meta)is dict and type(meta.get('spec'))is dict and type(meta['spec'].get('contract'))is str and
             meta['spec']['contract']and not meta['spec']['contract'].startswith('grouped.document/1:'),'invalid grouped document contract')
        meta['spec']['contract']=self.prefix+meta['spec']['contract']
        return p,dict(state=state,meta=meta)

def dictand_group(state,g,names):
    return set(state[g])==set(names)and not any(k in state for k in names)

class GroupedDocumentStore(_Mapping):
    def read(self):return self.project(self.storage.read())
    def commit(self,prior,next):return self.storage.commit(*self.flatten(prior,next))

class AsyncGroupedDocumentStore(_Mapping):
    async def read(self):return self.project(await self.storage.read())
    async def commit(self,prior,next):return await self.storage.commit(*self.flatten(prior,next))
