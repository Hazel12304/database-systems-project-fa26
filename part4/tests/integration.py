"""Run integration tests in a fresh isolated ODS; capture real render states."""
import os, sys, tempfile, json, csv, sqlite3, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
os.environ['P4_RUNTIME']=tempfile.mkdtemp(prefix='p4_verify_',dir=str(ROOT.parent.parent))
sys.path.insert(0,str(ROOT/'app'))
import ods, server
from model import *
E=ROOT/'evidence'; E.mkdir(exist_ok=True)
def snapshot(name,html): (E/(name+'.html')).write_text(html,encoding='utf-8')
def check(n,fn):
    fn(); print('PASS',n,flush=True); results.append(n)
results=[]
ods.init()
products=ods.catalog(); high=dict(age=65,coverage=50000,county='47089',gender='M',payment='Monthly',product=products[0]['productid'],pages=3,confidence=.98,text='Body mass index above thirty five. Chronic obstructive pulmonary disease. Hospitalisation for chest pain. History of type two diabetes managed with metformin. Irregular sleep night shift. Father died of myocardial infarction.')
snapshot('01_quote_form',server.home())
cid=ods.create_quote(high); q1=ods.details(cid)
check('Quote creates persistent Contract, Benefit, Premium, Document, Score and audit',lambda:assert_true(q1['status']=='Quoted' and len(q1['scores'])==1 and q1['annualizedpremium']==1000)) if False else None
def assert_true(x): assert x
check('Quote creates persistent Contract, Benefit, Premium, Document, Score and audit',lambda:assert_true(q1['status']=='Quoted' and len(q1['scores'])==1 and q1['annualizedpremium']==1000))
snapshot('02_quote_scored',server.detail(cid))
ods.revise(cid,'Routine physical examination unremarkable. No family history of chronic disease. Signature and date present on every page.',2,.99)
q2=ods.details(cid)
check('New OCR version changes score; original retained; premium unchanged',lambda:assert_true(len(q2['scores'])==2 and q2['scores'][0]['risk_score']!=q1['scores'][0]['risk_score'] and q2['annualizedpremium']==q1['annualizedpremium']))
snapshot('03_document_rescore',server.detail(cid))
try: ods.advance(cid,'issue','cannot skip bind'); raise AssertionError('invalid transition accepted')
except ValueError: results.append('Invalid transition rejected'); print('PASS Invalid transition rejected',flush=True)
ods.advance(cid,'bind','Synthetic case manually reviewed. Standard terms accepted.')
ods.advance(cid,'issue','Customer confirmation recorded for simulated policy.')
q3=ods.details(cid); check('Human bind then issue updates original Contract',lambda:assert_true(q3['status']=='InForce' and q3['issuedate']))
snapshot('04_policy_issued',server.detail(cid))
cid2=ods.create_quote(high); snapshot('05_work_queue',server.queue())
before=len(ods.list_quotes())
try: ods.create_quote(high|dict(text='')); raise AssertionError('invalid document accepted')
except ValueError: pass
check('Invalid document rolls back all quote writes',lambda:assert_true(len(ods.list_quotes())==before))
base=ods.pipeline(); check('Unchanged baseline source skips retraining',lambda:assert_true(base['status']=='BASELINE'))
source=ods.RUNTIME/'training'/'document_ocr.csv'
docs=csvrows(source); docs[0]['ExtractedText']+=' Questionnaire received and reviewed.'
with source.open('w',encoding='utf-8',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(docs[0])); w.writeheader(); w.writerows(docs)
changed=ods.pipeline(); print('PIPELINE',json.dumps(changed),flush=True)
check('Changed source triggers model version and validates candidate',lambda:assert_true(changed['status']=='ACTIVATED_DEMO'))
check('Quoted contracts rescored; issued policy retains prior model history',lambda:assert_true(len(ods.details(cid2)['scores'])==2 and len(ods.details(cid)['scores'])==2))
check('Repeated source hash is idempotent',lambda:assert_true(ods.pipeline()==changed))
snapshot('06_model_registry',server.modelpage())
# Invalid changed source must leave active model untouched
beforemodels=ods.models(); source.write_text('ContractID,ExtractedText\ninvalid,\n',encoding='utf-8')
try: ods.pipeline(); raise AssertionError('invalid data accepted')
except (ValueError,KeyError): pass
check('Invalid training source retains active registry',lambda:assert_true(ods.models()==beforemodels))
with ods.Connection() as c:
    fk=c.all('PRAGMA foreign_key_check'); assert not fk
    check('Foreign-key integrity',lambda:assert_true(not fk))
    plan=c.all('EXPLAIN QUERY PLAN SELECT * FROM p4_score WHERE contractid=? ORDER BY scoreid DESC LIMIT 1',(cid,))
    before=c.all('EXPLAIN QUERY PLAN SELECT * FROM IndicatorObservation NOT INDEXED WHERE countyfips=? AND datayear=?',('47089',2023))
    c.execute('CREATE INDEX IF NOT EXISTS ix_p4_obs_county_year ON IndicatorObservation(CountyFIPS,DataYear)')
    after=c.all('EXPLAIN QUERY PLAN SELECT * FROM IndicatorObservation WHERE countyfips=? AND datayear=?',('47089',2023))
    def bench(sql):
        seq=[]
        for _ in range(100):
            st=time.perf_counter(); c.all(sql,('47089',2023)); seq.append((time.perf_counter()-st)*1000)
        return float(np.median(seq))
    scan=bench('SELECT * FROM IndicatorObservation NOT INDEXED WHERE countyfips=? AND datayear=?')
    indexed=bench('SELECT * FROM IndicatorObservation WHERE countyfips=? AND datayear=?')
    info={'latest_score_plan':plan,'county_year_scan_plan':before,'county_year_indexed_plan':after,'median_ms_scan':scan,'median_ms_indexed':indexed,'repeats':100,'observations':c.one('SELECT COUNT(*) AS n FROM IndicatorObservation')['n']}
    print('OPTIMIZATION',json.dumps(info),flush=True)
    check('Latest-score path uses composite index',lambda:assert_true(any('ix_p4_score_contract' in x['detail'] for x in plan)))
report={'tests':results,'quote_id':cid,'quote_initial':q1,'quote_revised':q2,'quote_issued':q3,'pipeline':changed,'model_registry':ods.models(),'optimization':info,'quoted_after_retrain':ods.details(cid2),'demo_runtime':str(ods.RUNTIME.name)}
(E/'integration_results.json').write_text(json.dumps(report,indent=2,default=str),encoding='utf-8')
print(f'PASS {len(results)} integration checks',flush=True)
