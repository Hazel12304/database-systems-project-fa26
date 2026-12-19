"""Exercise actual HTTP request parser and route handlers without external/loopback networking."""
import io, os, sys, tempfile, urllib.parse
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
os.environ['P4_RUNTIME']=tempfile.mkdtemp(prefix='p4_routes_',dir=str(ROOT.parent.parent))
sys.path.insert(0,str(ROOT/'app'))
import ods, server
ods.init()
class MemoryHandler(server.Handler):
    def setup(self):
        self.rfile=io.BytesIO(self.request); self.wfile=io.BytesIO()
    def finish(self): self.response=self.wfile.getvalue()
    def log_message(self,*args): pass
def request(method,path,d=None):
    body=urllib.parse.urlencode(d or {}).encode()
    raw=f'{method} {path} HTTP/1.0\r\nHost: localhost\r\nContent-Type: application/x-www-form-urlencoded\r\nContent-Length: {len(body)}\r\n\r\n'.encode()+body
    return MemoryHandler(raw,('127.0.0.1',0),None).response.decode('utf-8')
assert '200 OK' in request('GET','/')
d=dict(age=65,gender='M',coverage=50000,county='47089',payment='Monthly',product=ods.catalog()[0]['productid'],pages=3,confidence=.98,text='Body mass index above thirty five. Chronic obstructive pulmonary disease.')
r=request('POST','/quote',d); assert '303 See Other' in r
url=[x.split(': ',1)[1] for x in r.splitlines() if x.startswith('Location:')][0]
cid=int(url.rsplit('=',1)[1]); assert 'Quoted' in request('GET',url)
assert '303 See Other' in request('POST','/revise',dict(id=cid,text='Routine physical examination unremarkable.',pages=2,confidence=.99))
assert '400 Bad Request' in request('POST','/advance',dict(id=cid,action='issue',reason='invalid'))
assert '303 See Other' in request('POST','/advance',dict(id=cid,action='bind',reason='manual review'))
assert '303 See Other' in request('POST','/advance',dict(id=cid,action='issue',reason='customer confirmation'))
assert 'InForce' in request('GET',url)
assert '200 OK' in request('GET','/queue')
assert '200 OK' in request('GET','/models')
assert '303 See Other' in request('POST','/pipeline')
assert '404 Not Found' in request('GET','/unknown')
print('PASS 12 HTTP parser/route assertions (in-memory transport)')
