"""Native wire no-dispatch controls. Compile the source test client using a pinned Portal."""
import pathlib,subprocess,sys,time
P=pathlib.Path(sys.argv[1]).resolve()
LIMIT=8*1024*1024
read=b'{"op":"read","args":[]}\n'
def call(data,mode="normal"):
 return subprocess.run([P,mode],input=data,capture_output=True,timeout=15)
bad=[b'',read[:-1],read+b' ',read+read,read[:-1]+b'\r\n',b'\xef\xbb\xbf'+read,b'\xff\n',
 b'{"op":"read","op":"read","args":[]}\n',b'{"op":"read","\\u006fp":"read","args":[]}\n',
 b'{"op":"read","args":0}\n',b'{"op":"read","args":[0]}\n',b'{"op":"run","args":[]}\n',
 b'{"op":"read","args":[],"extra":0}\n',b'{"op":"commit","args":[]}\n',b'{"op":"commit","args":[{},{}]}\n',
 b'{"op":"commit","args":[{"state":{}},{"state":{}}]}\n',
 b'{"op":"commit","args":[{"state":{},"meta":null},{"state":{},"meta":{}}]}\n',
 b'{"op":"commit","args":[{"state":{"nested":[{"x":0,"\\u0078":1}]}},{"state":{},"meta":{}}]}\n',
 b'{"op":"commit","args":[{"state":{"\\ud800":1}},{"state":{},"meta":{}}]}\n',
 b'{"op":"commit","args":[{"state":{"x":"\\udc00"}},{"state":{},"meta":{}}]}\n',
 b'{"op":"commit","args":[{"state":{"\\ud83d\\ude00":0,"'+ "😀".encode()+b'":1}},{"state":{},"meta":{}}]}\n',
 b'x'*(LIMIT+1)]
for n in (b'NaN',b'1e999',b'9007199254740992',b'9007199254740992.0',b'9.007199254740992e15',b'-9007199254740993',b'-0',b'-0.0',b'-0e0',b'-1e-999'):
 bad.append(b'{"op":"commit","args":[{"state":{},"opaque":{"token":'+n+b'}},{"state":{},"meta":{}}]}\n')
for x in bad:
 r=call(x);assert r.returncode!=0 and not r.stdout,(x[:120],r)
assert call(read).stdout==b'{"result":{"state":{}}}\n'
exact=read[:-1]+b' '*(LIMIT-len(read))+b'\n'
assert len(exact)==LIMIT and call(exact).stdout==b'{"result":{"state":{}}}\n'
r=call(read,"output-bound");assert r.returncode==0 and len(r.stdout)==LIMIT,(r.returncode,len(r.stdout),r.stderr)
for mode in ("signed-output","unsafe-output","output-over"):
 r=call(read,mode);assert r.returncode and not r.stdout
good=b'{"op":"commit","args":[{"state":{"zero":0,"fraction":1.25,"max":9007199254740991.0,"x":"-0","unicode":"\\ud83d\\ude00"}},{"state":{},"meta":{}}]}\n'
assert call(good).stdout==b'{"result":true}\n'
r=call(good,"echo");assert r.returncode==0 and b'1.25' in r.stdout and "😀".encode() in r.stdout
# LF alone cannot dispatch.
p=subprocess.Popen([P,"normal"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
p.stdin.write(read);p.stdin.flush();time.sleep(0.1);assert p.poll() is None
out,err=p.communicate(timeout=15);assert p.returncode==0 and out==b'{"result":{"state":{}}}\n'
print(len(bad),"malformed native frames without ACK; exact 8MiB input/output; negative zero output and unsafe number refusal; Unicode/decimal valid; EOF PASS")
