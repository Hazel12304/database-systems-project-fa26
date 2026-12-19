"""Part IV ODS workflow; SQLite demo and optional PostgreSQL connectivity."""
import os, sqlite3, shutil, json, hashlib, datetime, secrets, re
from pathlib import Path
from model import *
RUNTIME=Path(os.environ.get('P4_RUNTIME',str(ROOT/'runtime'))).resolve()
DB=RUNTIME/'ods.sqlite'
DSN=os.environ.get('P4_DATABASE_URL')
def now(): return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')
def today(): return datetime.date.today().isoformat()
class Connection:
    def __enter__(self):
        if DSN:
            import psycopg
            from psycopg.rows import dict_row
            self.c=psycopg.connect(DSN,row_factory=dict_row)
            # Serialize small demo workflow transactions across all application processes.
            self.c.execute('SELECT pg_advisory_xact_lock(243304)')
        else:
            self.c=sqlite3.connect(DB,timeout=30); self.c.row_factory=sqlite3.Row
            self.c.execute('PRAGMA foreign_keys=ON'); self.c.execute('BEGIN IMMEDIATE')
        return self
    def __exit__(self,typ,val,tb):
        try: self.c.rollback() if typ else self.c.commit()
        finally: self.c.close()
    def execute(self,q,args=()):
        return self.c.execute(q.replace('?','%s') if DSN else q,args)
    def one(self,q,args=()):
        a=self.execute(q,args).fetchone(); return {k.lower():a[k] for k in a.keys()} if a is not None else None
    def all(self,q,args=()): return [{k.lower():x[k] for k in x.keys()} for x in self.execute(q,args).fetchall()]
    def id(self,t,k):
        return self.one(f'SELECT COALESCE(MAX({k}),0)+1 AS n FROM {t}')['n']
    def insert(self,t,row):
        self.execute(f"INSERT INTO {t} ({','.join(row)}) VALUES ({','.join('?' for _ in row)})",tuple(row.values()))
def audit(c,cid,event,actor,detail):
    c.insert('p4_audit',dict(auditid=c.id('p4_audit','auditid'),contractid=cid,event=event,actor=actor,detail=detail,at=now()))
def register(c,m,hashvalue,state):
    c.insert('p4_model',dict(version=m['version'],cutoff=m['review_cutoff'],source_hash=hashvalue,model_json=json.dumps(m),metrics_json=json.dumps(m.get('metrics',{})),created_at=now(),state=state))
def init():
    RUNTIME.mkdir(parents=True,exist_ok=True); (RUNTIME/'documents').mkdir(exist_ok=True); (RUNTIME/'training').mkdir(exist_ok=True)
    for name in ('contract_sample.csv','document_ocr.csv'):
        dst=RUNTIME/'training'/name
        if not dst.exists(): shutil.copy2(PART3/'data'/name,dst)
    if not DSN and not DB.exists(): shutil.copy2(ROOT/'data'/'ods_seed.sqlite',DB)
    with Connection() as c:
        for q in (ROOT/'schema'/'08_workflow.sql').read_text(encoding='utf-8-sig').split(';'):
            if q.strip(): c.execute(q)
        if not c.one("SELECT version FROM p4_model WHERE state='ACTIVE'"):
            original=load_model(); fp=fingerprint([PART3/'data'/'contract_sample.csv',PART3/'data'/'document_ocr.csv'])
            register(c,original,fp,'ACTIVE')
            c.insert('p4_pipeline',dict(source_hash=fp,modelversion=original['version'],status='BASELINE',checked_at=now()))
        if not c.one("SELECT ProductID AS id FROM Product WHERE PlanCode='P4-DEMO-AH'"):
            for code,name,lob,rate in [('P4-DEMO-AH','Demo critical illness','AH',20),('P4-DEMO-LIFE','Demo term life','Life',12)]:
                c.insert('Product',dict(ProductID=c.id('Product','ProductID'),LineOfBusiness=lob,ProductType='Plan',PlanCode=code,ProductName=name,BaseAnnualRate=rate,EffectiveDate=today()))
        # Dedicated synthetic agents for each plan line, preserving license relationships.
        for lob,sit in [('AH','P4-DEMO-AGENT'),('Life','P4-DEMO-AGENT-LIFE')]:
            if c.one("SELECT AgentContractID AS id FROM AgentContract WHERE SitCode=?",(sit,)): continue
            z=c.one("SELECT Zip AS zip,StateCode AS statecode FROM ZipCode ORDER BY Zip LIMIT 1")
            pid=c.id('Party','PartyID'); lid=c.id('License','LicenseID'); wid=c.id('WritingNumber','WritingNumberID')
            c.insert('Party',dict(PartyID=pid,PartyType='Person',LastName='DemoAgent',FirstName='Part4',SSN_TIN=sit,TINType='SSN',Zip=z['zip']))
            c.insert('License',dict(LicenseID=lid,PartyID=pid,LicenseState=z['statecode'],LicenseNumber=sit,LineOfBusiness=lob))
            c.insert('WritingNumber',dict(WritingNumberID=wid,LicenseID=lid,CompanyCode='COL',WritingNumber=sit,Status='Active'))
            c.insert('AgentContract',dict(AgentContractID=c.id('AgentContract','AgentContractID'),SitCode=sit,WritingNumberID=wid,ContractType='Primary',Level='Agent',CommissionRate=0.05,StartDate=today()))
def active(c):
    return json.loads(c.one("SELECT model_json FROM p4_model WHERE state='ACTIVE'")['model_json'])
def catalog():
    with Connection() as c: return c.all("SELECT productid,plancode,productname,lineofbusiness,baseannualrate FROM Product WHERE plancode LIKE 'P4-DEMO-%' ORDER BY productid")
def save_doc(c,cid,text,pages,confidence):
    text=text.strip()
    if not text or len(text)>20000 or not 1<=int(pages)<=100 or not 0<=float(confidence)<=1: raise ValueError('Invalid OCR: text, pages, or confidence')
    raw=text.encode('utf-8'); sha=hashlib.sha256(raw).hexdigest()
    file=RUNTIME/'documents'/f'{sha}.txt'
    if not file.exists():
        temp=file.with_name(file.name+'.'+secrets.token_hex(4)+'.tmp'); temp.write_bytes(raw); os.replace(temp,file)
    did=c.id('Document','DocumentID')
    c.insert('Document',dict(DocumentID=did,DocumentType='UnderwritingQuestionnaire',StorageURI=f'documents/{sha}.txt#{did}',MimeType='text/plain',SHA256=sha,SizeBytes=len(raw),CapturedAt=now(),Sensitivity='Internal',RetentionUntil=None,ExtractedMetadata=json.dumps({'synthetic':True,'page_count':int(pages),'ocr_confidence':float(confidence)}),ContractID=cid))
    return did
def read_text(c,did):
    d=c.one('SELECT sha256 FROM Document WHERE documentid=?',(did,))
    raw=(RUNTIME/'documents'/f"{d['sha256'].strip()}.txt").read_bytes()
    if hashlib.sha256(raw).hexdigest()!=d['sha256'].strip(): raise ValueError('Document SHA-256 mismatch')
    return raw.decode('utf-8')
def feature_row(c,cid):
    row=c.one("""SELECT i.age AS age,i.gender,i.countyfips,i.documentid,i.account_type,i.page_count,i.confidence,
        p.lineofbusiness,k.paymentmode,COUNT(b.benefitid) AS benefit_count,
        SUM(b.coverageamount) AS coverage,SUM(pr.annualizedpremium) AS premium
        FROM p4_input i JOIN Contract k ON k.contractid=i.contractid JOIN Product p ON p.productid=k.productid
        JOIN ContractBenefit b ON b.contractid=k.contractid JOIN ContractPremium pr ON pr.benefitid=b.benefitid
        WHERE i.contractid=? GROUP BY i.age,i.gender,i.countyfips,i.documentid,i.account_type,i.page_count,i.confidence,p.lineofbusiness,k.paymentmode""",(cid,))
    return enrich(dict(InsuredAge=row['age'],Gender=row['gender'],CountyFIPS=row['countyfips'].strip(),AccountType=row['account_type'],PageCount=row['page_count'],OCRConfidence=row['confidence'],LineOfBusiness=row['lineofbusiness'],PaymentMode=row['paymentmode'],BenefitCount=row['benefit_count'],CoverageAmount=float(row['coverage']),AnnualPremium=float(row['premium']),ExtractedText=read_text(c,row['documentid'])),county_index()),row['documentid']
def rescore(c,cid,m=None):
    m=m or active(c); row,did=feature_row(c,cid)
    existing=c.one('SELECT scoreid FROM p4_score WHERE contractid=? AND documentid=? AND modelversion=?',(cid,did,m['version']))
    if existing: return
    p=score(row,m); flag=int(p>=m['review_cutoff'])
    c.insert('p4_score',dict(scoreid=c.id('p4_score','scoreid'),contractid=cid,documentid=did,modelversion=m['version'],risk_score=p,review_flag=flag,cutoff=m['review_cutoff'],scored_at=now()))
    audit(c,cid,'SCORED','pipeline',f"Model {m['version']}; {'REVIEW' if flag else 'STANDARD'}; advisory only")
def create_quote(d):
    age=int(d['age']); cov=float(d['coverage']); county=d['county'].strip(); pages=int(d['pages']); conf=float(d['confidence'])
    if not 18<=age<=90 or not 1000<=cov<=1000000 or d['gender'] not in ('F','M') or d['payment'] not in ('Monthly','Annual','Quarterly','SemiAnnual'): raise ValueError('Invalid quote values')
    if not re.fullmatch(r'\d{5}',county): raise ValueError('Use a 5-digit county FIPS')
    with Connection() as c:
        z=c.one('SELECT zip FROM ZipCode WHERE primarycountyfips=? ORDER BY zip LIMIT 1',(county,))
        if not z: raise ValueError('County has no matching ZIP in Part II ODS')
        prod=c.one("SELECT productid,baseannualrate,lineofbusiness FROM Product WHERE productid=? AND plancode LIKE 'P4-DEMO-%'",(int(d['product']),))
        if not prod: raise ValueError('Choose a demo product')
        cid=c.id('Contract','ContractID'); pid=c.id('Party','PartyID'); bill=c.id('BillingAccount','BillingAccountID'); bid=c.id('ContractBenefit','BenefitID')
        agent=c.one("SELECT agentcontractid,commissionrate FROM AgentContract WHERE sitcode=?",("P4-DEMO-AGENT-LIFE" if prod["lineofbusiness"]=="Life" else "P4-DEMO-AGENT",))
        number='P4-'+secrets.token_hex(5).upper()
        c.insert('Party',dict(PartyID=pid,PartyType='Person',LastName='Synthetic',FirstName=f'Applicant {cid}',SSN_TIN='SYN-'+str(cid),TINType='SSN',Gender=d['gender'],Zip=z['zip']))
        c.insert('BillingAccount',dict(BillingAccountID=bill,BillingName=f'Synthetic applicant {cid}',BillingAddress='Demo address',Zip=z['zip'],OnlineBillingFlag=True,ActivityStatus='Active'))
        c.insert('Contract',dict(ContractID=cid,ContractNumber=number,CompanyCode='COL',ProductID=prod['productid'],BillingAccountID=bill,Status='Quoted',StatusDate=today(),QuoteDate=today(),PaymentMode=d['payment']))
        c.insert('ContractBenefit',dict(BenefitID=bid,ContractID=cid,ProductID=prod['productid'],CoverageAmount=cov,EffectiveDate=today()))
        premium=round(float(prod['baseannualrate'])*cov/1000,2)
        c.insert('ContractPremium',dict(PremiumID=c.id('ContractPremium','PremiumID'),BenefitID=bid,SellingAgentContractID=agent['agentcontractid'],AnnualizedPremium=premium,CommissionRate=agent['commissionrate'],AppSignDate=today()))
        for role in ('Owner','Payer','Insured'):
            c.insert('ContractParty',dict(ContractPartyID=c.id('ContractParty','ContractPartyID'),ContractID=cid,PartyID=pid,Role=role,StartDate=today()))
        did=save_doc(c,cid,d['text'],pages,conf)
        c.insert('p4_input',dict(contractid=cid,age=age,gender=d['gender'],countyfips=county,documentid=did,account_type='Individual',page_count=pages,confidence=conf))
        audit(c,cid,'QUOTE_CREATED','customer-demo',f'Standard annual premium {premium:.2f}; synthetic data only')
        rescore(c,cid)
    return cid
def revise(cid,text,pages,conf):
    with Connection() as c:
        q=c.one('SELECT status FROM Contract WHERE contractid=?',(cid,))
        if not q or q['status']!='Quoted' or not c.one('SELECT contractid FROM p4_input WHERE contractid=?',(cid,)): raise ValueError('Only Part IV quoted contracts may be revised')
        did=save_doc(c,cid,text,int(pages),float(conf))
        c.execute('UPDATE p4_input SET documentid=?,page_count=?,confidence=? WHERE contractid=?',(did,int(pages),float(conf),cid))
        audit(c,cid,'DOCUMENT_REVISED','customer-demo','New OCR version'); rescore(c,cid)
def advance(cid,action,reason):
    if not reason.strip() or len(reason)>500: raise ValueError('Human reason required')
    with Connection() as c:
        q=c.one('SELECT k.status FROM Contract k JOIN p4_input i ON i.contractid=k.contractid WHERE k.contractid=?',(cid,))
        if not q: raise ValueError('Unknown demo contract')
        expected,new=('Quoted','Bound') if action=='bind' else ('Bound','InForce') if action=='issue' else (None,None)
        if q['status']!=expected: raise ValueError('Illegal state transition')
        c.execute('UPDATE Contract SET status=?,statusdate=?,issuedate=CASE WHEN ?=\'InForce\' THEN ? ELSE issuedate END WHERE contractid=?',(new,today(),new,today(),cid))
        audit(c,cid,new.upper(),'underwriter-demo',reason)
def list_quotes():
    with Connection() as c: return c.all("""SELECT k.contractid,k.contractnumber,k.status,k.quotedate,p.productname,s.risk_score,s.review_flag,s.modelversion
        FROM Contract k JOIN p4_input i ON i.contractid=k.contractid JOIN Product p ON p.productid=k.productid
        JOIN p4_score s ON s.scoreid=(SELECT scoreid FROM p4_score WHERE contractid=k.contractid ORDER BY scoreid DESC LIMIT 1)
        ORDER BY k.contractid DESC""")
def details(cid):
    with Connection() as c:
        q=c.one("""SELECT k.contractid,k.contractnumber,k.status,k.quotedate,k.issuedate,p.productname,i.age,i.countyfips,i.page_count,i.confidence,
        b.coverageamount,pr.annualizedpremium FROM Contract k JOIN p4_input i ON i.contractid=k.contractid
        JOIN Product p ON p.productid=k.productid JOIN ContractBenefit b ON b.contractid=k.contractid JOIN ContractPremium pr ON pr.benefitid=b.benefitid WHERE k.contractid=?""",(cid,))
        if not q: raise ValueError('Unknown quote')
        q['scores']=c.all('SELECT scoreid,documentid,modelversion,risk_score,cutoff,review_flag,scored_at FROM p4_score WHERE contractid=? ORDER BY scoreid DESC',(cid,))
        q['audit']=c.all('SELECT event,actor,detail,at FROM p4_audit WHERE contractid=? ORDER BY auditid DESC',(cid,))
        return q
def pipeline():
    paths=[RUNTIME/'training'/x for x in ('contract_sample.csv','document_ocr.csv')]
    fp=fingerprint(paths)
    with Connection() as c:
        existing=c.one('SELECT * FROM p4_pipeline WHERE source_hash=?',(fp,))
        if existing: return existing
        old=load_model()
    candidate=retrain(*paths,old)
    if fingerprint(paths)!=fp: raise ValueError('Source changed during training; retry')
    met=candidate['metrics']; passed=met['roc_auc']>=max(.65,met['parent_reference_auc']-.03)
    with Connection() as c:
        existing=c.one('SELECT * FROM p4_pipeline WHERE source_hash=?',(fp,))
        if existing: return existing
        if passed: c.execute("UPDATE p4_model SET state='RETIRED' WHERE state='ACTIVE'")
        register(c,candidate,fp,'ACTIVE' if passed else 'REJECTED')
        c.insert('p4_pipeline',dict(source_hash=fp,modelversion=candidate['version'],status='ACTIVATED_DEMO' if passed else 'REJECTED',checked_at=now()))
        if passed:
            for q in c.all("SELECT k.contractid FROM Contract k JOIN p4_input i ON i.contractid=k.contractid WHERE k.status='Quoted'"):
                rescore(c,q['contractid'],candidate)
        audit(c,None,'RETRAINED','pipeline',json.dumps(met))
        return c.one('SELECT * FROM p4_pipeline WHERE source_hash=?',(fp,))
def models():
    with Connection() as c: return c.all('SELECT version,cutoff,source_hash,state,metrics_json,created_at FROM p4_model ORDER BY created_at DESC')


