if __package__:
    from .janus_service import bind_sqlite
else:
    from janus_service import bind_sqlite
if __package__:
    from .compose_model import info,project,write,load,quote,schema,require
else:
    from compose_model import info,project,write,load,quote,schema,require

class Adapter:
    def __init__(self,tables):self.tables=tables
    def view(self,db):
        # RC13 calls view at the transaction boundary before quoting its alternatives.
        self.current=info(db,self.tables)
        self.pinned={}
        return self.current
    def quote(self,db,x):
        pin=x['pin']
        if pin not in self.pinned:
            b=load(db,pin)
            require(self.current==project(b),'application changed, compare again')
            self.pinned[pin]=b
        b=self.pinned[pin]
        return quote(b['variants'][x['index']])
    def apply(self,db,x):
        write(db,self.pinned[x['pin']],x['index'])
        db.execute('INSERT OR REPLACE INTO trial_last VALUES(1,?,?)',(x['pin'],x['index']))
    def undo(self,db):
        pin,i=db.execute('SELECT pin,idx FROM trial_last WHERE id=1').fetchone()
        write(db,load(db,pin),i,True)
        db.execute('DELETE FROM trial_last')
def bind(db,tables,create):
    if create:
        schema(db)
        db.execute('CREATE TABLE trial_last(id INTEGER PRIMARY KEY,pin TEXT,idx INTEGER)')
    return bind_sqlite(db,Adapter(tables),contract='compose/1/'+','.join(tables),gate='ok_for_adoption',create=create)
