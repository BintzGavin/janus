"""The application owns a food bank's stock and unissued packing slips."""
import sqlite3

def seed(file):
    db=sqlite3.connect(file)
    db.executescript("""
      CREATE TABLE stock(revision INTEGER, chilled INTEGER, dry INTEGER);
      INSERT INTO stock VALUES (42,6,20);
      CREATE TABLE slips(serial INTEGER PRIMARY KEY, boxes INTEGER, bags INTEGER);
      INSERT INTO slips VALUES (40,2,3);
    """)
    db.close()

def view(db):
    revision,cold,dry=db.execute("SELECT * FROM stock").fetchone()
    return dict(revision=revision,cold=cold,dry=dry,
                slips=[list(row) for row in db.execute("SELECT * FROM slips ORDER BY serial")])

def quote(db,choice):
    s=view(db)
    x,y=choice['boxes'],choice['bags']
    if not all(type(n)is int and 0<=n<=100 for n in [x,y]):raise ValueError('invalid quantity')
    return dict(ok=x<=s['cold'] and 3*x+y<=s['dry'] and x+y>0,
                meals=x*5+y,coldLeft=s['cold']-x,dryLeft=s['dry']-3*x-y)

def apply(db,choice):
    q=quote(db,choice)
    if not q['ok']:raise ValueError('insufficient stock')
    db.execute('UPDATE stock SET revision=revision+1,chilled=?,dry=?',(q['coldLeft'],q['dryLeft']))
    db.execute('INSERT INTO slips SELECT revision,?,? FROM stock',(choice['boxes'],choice['bags']))

def undo(db):
    serial,x,y=db.execute('SELECT * FROM slips WHERE serial=(SELECT revision FROM stock)').fetchone()
    db.execute('DELETE FROM slips WHERE serial=?',(serial,))
    db.execute('UPDATE stock SET revision=revision+1,chilled=chilled+?,dry=dry+?',(x,3*x+y))

