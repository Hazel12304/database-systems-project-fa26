"""Local browser workflow, no external services or real personal data."""
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import parse_qs,urlparse
from html import escape
import threading, time, os, json
from ods import *
def e(s): return escape(str(s))
CSS="""
*{box-sizing:border-box}body{margin:0;background:#f2f5f8;color:#172b3b;font:16px 'Segoe UI',Arial,sans-serif}header{background:#163447;color:white;padding:24px 5vw;display:flex;justify-content:space-between;align-items:center}header strong{font-size:24px}header small{color:#b5d7de}nav a{color:white;margin:0 9px;font-size:15px}main{max-width:1150px;margin:25px auto;padding:0 25px}h1{font-size:30px;margin:0 0 12px}h2{font-size:20px;margin:14px 0}p{line-height:1.5}.notice{background:#e7f2f3;border-left:4px solid #247a81;padding:12px 15px;color:#214e57;margin-bottom:18px}.grid{display:grid;grid-template-columns:1fr 1fr;gap:18px}.card{background:white;padding:20px;border:1px solid #dce4ea;border-radius:10px;margin-bottom:18px;box-shadow:0 2px 8px #1e31440b}label{display:block;margin:8px 0 4px;font-weight:600;font-size:14px}input,select,textarea{font:inherit;border:1px solid #b9c8d3;border-radius:6px;padding:9px;width:100%;background:white;color:#172b3b}textarea{min-height:100px}button,.btn{display:inline-block;background:#16777d;color:white;font-weight:600;border:0;padding:10px 16px;text-decoration:none;border-radius:6px;cursor:pointer;margin-top:12px}button:hover,.btn:hover{background:#126267}table{width:100%;border-collapse:collapse;font-size:14px}th,td{text-align:left;padding:10px 8px;border-bottom:1px solid #e1e8ed;vertical-align:top}th{background:#edf3f7;color:#33556b}a{color:#116d77}small{color:#526d7d}.tag{font-weight:600;color:#14715d}.review{color:#a95315;font-weight:700}.kpi{font-size:30px;font-weight:700;margin:5px 0}.sub{font-size:14px;color:#536c7a}.row{display:flex;gap:20px;align-items:start}.row>*{flex:1}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px}.error{background:#fff0ed;color:#8f3020;padding:12px}.split{display:grid;grid-template-columns:repeat(3,1fr);gap:15px}.audit{font-size:13px;line-height:1.45}footer{text-align:center;color:#536c7a;margin:25px}@media(max-width:700px){.grid,.split{grid-template-columns:1fr}header{display:block}.row{display:block}main{padding:0 10px}table{display:block;overflow:auto}}
"""
def layout(title,body):
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)}</title><style>{CSS}</style></head><body><header><div><strong>PolicyFlow</strong><br><small>NYU Database Systems | Part IV</small></div><nav><a href="/">New quote</a><a href="/queue">Work queue</a><a href="/models">Model registry</a></nav></header><main><h1>{e(title)}</h1><div class="notice">Educational demo only. All applicant inputs must be synthetic. The risk score supports human review; it never sets a premium or denies a policy.</div>{body}</main><footer>Part IV · Enterprise Data Architecture · Local demonstration</footer></body></html>"""
def table(headers,rows):
    return '<table><thead><tr>'+''.join(f'<th>{e(h)}</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join(f'<td>{v}</td>' for v in r)+'</tr>' for r in rows)+'</tbody></table>'
def badge(flag): return '<span class="review">Review recommended</span>' if flag else '<span class="tag">Standard review</span>'
def home():
    options=''.join(f'<option value="{p["productid"]}">{e(p["productname"])} — ${float(p["baseannualrate"]):.2f} / $1,000</option>' for p in catalog())
    return layout('Create a quote',f"""<div class="card"><h2>Application and OCR document</h2><form action="/quote" method="post"><div class="grid"><div><label>Insurance product</label><select name="product">{options}</select><label>Coverage amount ($)</label><input name="coverage" type="number" min="1000" max="1000000" value="50000" required><label>Payment mode</label><select name="payment"><option>Monthly</option><option>Annual</option><option>Quarterly</option><option>SemiAnnual</option></select><label>County FIPS (from Part II)</label><input name="county" pattern="[0-9]{{5}}" value="47089" required></div><div><label>Applicant age (synthetic)</label><input name="age" type="number" value="65" min="18" max="90" required><label>Gender (synthetic feature)</label><select name="gender"><option>M</option><option>F</option></select><label>Document page count</label><input name="pages" type="number" min="1" max="100" value="3"><label>OCR confidence</label><input name="confidence" type="number" min="0" max="1" step=".001" value=".98"></div></div><label>Extracted OCR text</label><textarea name="text" required>Body mass index above thirty five. Chronic obstructive pulmonary disease. Hospitalisation for chest pain. History of type two diabetes managed with metformin. Irregular sleep night shift. Father died of myocardial infarction.</textarea><button>Create quote and score</button></form></div>""")
def queue():
    rows=[[f'<a href="/contract?id={r["contractid"]}">{e(r["contractnumber"])}</a>',e(r['productname']),e(r['status']),f'{100*r["risk_score"]:.2f}%',badge(r['review_flag']),e(r['modelversion'])] for r in list_quotes()]
    return layout('Quote and policy work queue','<div class="card">'+table(['Contract','Product','Status','Score','Routing','Model'],rows)+'</div>')
def detail(cid):
    q=details(cid); s=q['scores'][0]; status=q['status']
    history=table(['Score ID','Document','Model','Risk','Cutoff','Routing'],[[e(r['scoreid']),e(r['documentid']),e(r['modelversion']),f'{100*r["risk_score"]:.2f}%',f'{100*r["cutoff"]:.2f}%',badge(r['review_flag'])] for r in q['scores']])
    audit_table=table(['Event','Actor','Detail','UTC timestamp'],[[e(r['event']),e(r['actor']),e(r['detail']),e(r['at'])] for r in q['audit']])
    actions=''
    if status in ('Quoted','Bound'):
        action='bind' if status=='Quoted' else 'issue'
        actions=f'<div class="card"><h2>Human decision</h2><form action="/advance" method="post"><input type="hidden" name="id" value="{cid}"><input type="hidden" name="action" value="{action}"><label>Decision rationale (required)</label><input name="reason" required placeholder="Document human review rationale"><button>{"Bind quote" if action=="bind" else "Issue policy"}</button></form></div>'
    if status=='Quoted':
        actions+=f'<div class="card"><h2>Revise source document</h2><form action="/revise" method="post"><input type="hidden" name="id" value="{cid}"><label>Updated OCR text</label><textarea name="text" required>Routine physical examination unremarkable. No family history of chronic disease. Signature and date present on every page.</textarea><div class="row"><div><label>Pages</label><input name="pages" type="number" value="2"></div><div><label>Confidence</label><input name="confidence" type="number" step=".001" value=".99"></div></div><button>Save version and rescore</button></form></div>'
    return layout(q['contractnumber'],f"""<div class="split"><div class="card"><div class="sub">Workflow status</div><div class="kpi">{e(status)}</div><small>{e(q['productname'])}</small></div><div class="card"><div class="sub">Standard annual premium</div><div class="kpi">${float(q['annualizedpremium']):,.2f}</div><small>Coverage ${float(q['coverageamount']):,.0f}; unchanged by ML</small></div><div class="card"><div class="sub">Advisory risk score</div><div class="kpi">{100*s['risk_score']:.2f}%</div>{badge(s['review_flag'])}<br><small>Cutoff {100*s['cutoff']:.2f}%</small></div></div><div class="card"><h2>Persistent score history</h2>{history}</div>{actions}<div class="card"><h2>Audit history</h2>{audit_table}</div>""")
def modelpage():
    rows=[[e(r['version']),e(r['state']),f'{100*r["cutoff"]:.2f}%',e(r['source_hash'][:12]),e(json.loads(r['metrics_json']).get('roc_auc','Part III baseline')),e(r['created_at'])] for r in models()]
    return layout('Model registry and pipeline','<div class="card"><h2>Version history</h2>'+table(['Model','State','Review cutoff','Source hash','ROC-AUC','Created UTC'],rows)+'</div><div class="card"><h2>Training source monitor</h2><p>The background worker checks labeled CSV inputs every 60 seconds. Unchanged content is skipped; invalid or degraded candidates do not replace the active model.</p><form method="post" action="/pipeline"><button>Check for training updates now</button></form></div>')
class Handler(BaseHTTPRequestHandler):
    def show(self,html,status=200):
        data=html.encode('utf-8'); self.send_response(status); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data)
    def redirect(self,url): self.send_response(303); self.send_header('Location',url); self.end_headers()
    def do_GET(self):
        u=urlparse(self.path)
        try:
            if u.path=='/': self.show(home())
            elif u.path=='/queue': self.show(queue())
            elif u.path=='/contract': self.show(detail(int(parse_qs(u.query)['id'][0])))
            elif u.path=='/models': self.show(modelpage())
            else: self.show(layout('Not found','<p>Unknown route.</p>'),404)
        except Exception as ex: self.show(layout('Request failed','<div class="error">'+e(ex)+'</div>'),400)
    def do_POST(self):
        try:
            n=int(self.headers.get('Content-Length','0'))
            if n>50000: raise ValueError('Request too large')
            d={k:v[0] for k,v in parse_qs(self.rfile.read(n).decode(),keep_blank_values=True).items()}
            if self.path=='/quote': cid=create_quote(d); self.redirect(f'/contract?id={cid}')
            elif self.path=='/revise': cid=int(d['id']); revise(cid,d['text'],d['pages'],d['confidence']); self.redirect(f'/contract?id={cid}')
            elif self.path=='/advance': cid=int(d['id']); advance(cid,d['action'],d['reason']); self.redirect(f'/contract?id={cid}')
            elif self.path=='/pipeline': pipeline(); self.redirect('/models')
            else: self.show(layout('Not found','<p>Unknown route.</p>'),404)
        except Exception as ex: self.show(layout('Request failed','<div class="error">'+e(ex)+'</div><a href="/">Return to quote</a>'),400)
def watcher():
    while True:
        try: pipeline()
        except Exception as ex: print('Pipeline rejected input:',str(ex),flush=True)
        time.sleep(60)
if __name__=='__main__':
    init(); threading.Thread(target=watcher,daemon=True).start()
    port=int(os.environ.get('P4_PORT','8765')); print(f'PolicyFlow on http://127.0.0.1:{port}',flush=True)
    ThreadingHTTPServer(('127.0.0.1',port),Handler).serve_forever()
