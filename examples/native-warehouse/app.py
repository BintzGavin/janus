def view(db):
    revision,stock,shipped=db.execute('SELECT revision,stock,shipped FROM inventory').fetchone()
    return dict(revision=revision,stock=stock,shipped=shipped)
def quote(db,x):
    s=view(db);n=x['units']
    return dict(ok=type(n)is int and 0<n<=s['stock'],fulfill=n,cost=n*3,remaining=s['stock']-n)
def apply(db,x):
    q=quote(db,x)
    if not q['ok']:raise ValueError('insufficient stock')
    db.execute('INSERT INTO prior SELECT stock,shipped FROM inventory')
    db.execute('UPDATE inventory SET stock=?,shipped=shipped+?,revision=revision+1',(q['remaining'],q['fulfill']))
def undo(db):
    p=db.execute('SELECT stock,shipped FROM prior ORDER BY rowid DESC LIMIT 1').fetchone()
    if p is None:raise ValueError('nothing to undo')
    db.execute('UPDATE inventory SET stock=?,shipped=?,revision=revision+1',p)
    db.execute('DELETE FROM prior WHERE rowid=(SELECT max(rowid) FROM prior)')
