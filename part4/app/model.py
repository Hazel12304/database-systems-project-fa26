"""Portable implementation of the exact Part III selected logistic pipeline."""
import csv, hashlib, json, math, re
from collections import Counter
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
PART3=ROOT.parent/'part3'/'ml'
ORIGINAL=ROOT/'models'/'part3_original.json'
def load_model(path=ORIGINAL):
    return json.loads(Path(path).read_text(encoding='utf-8'))
def csvrows(path):
    with open(path,encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f))
def county_index():
    return {r['countyfips']:r for r in csvrows(PART3/'lake_results'/'county_risk_score.csv')}
def enrich(row, counties):
    row=dict(row); c=counties.get(row['CountyFIPS'])
    row['CountyPredictedDiabetes']=float(c['predicted_diabetes']) if c else float(np.median([float(x['predicted_diabetes']) for x in counties.values()]))
    row['CountyRiskTier']=c['risk_tier'] if c else 'Unknown'
    return row
def features(row,m):
    nums=[(float(row[k])-a)/b for k,a,b in zip(m['numeric'],m['numeric_mean'],m['numeric_scale'])]
    cats=[float(str(row[k])==str(v)) for k,values in zip(m['categories'],m['category_values']) for v in values]
    t=np.zeros(len(m['vocabulary']))
    for word,n in Counter(re.findall(r'(?u)\b\w\w+\b',row['ExtractedText'].lower())).items():
        i=m['vocabulary'].get(word)
        if i is not None: t[i]=(1+math.log(n))*m['idf'][i]
    norm=np.linalg.norm(t)
    if norm: t/=norm
    doc=[(float(row[k])-a)/b for k,a,b in zip(m['doc_numeric'],m['doc_mean'],m['doc_scale'])]
    return np.array(nums+cats+t.tolist()+doc)
def sigmoid(z): return 1/(1+np.exp(-np.clip(z,-60,60)))
def score(row,m): return float(sigmoid(features(row,m)@np.asarray(m['weights'])+m['intercept']))
def fingerprint(paths):
    h=hashlib.sha256()
    for path in paths:
        h.update(Path(path).name.encode()); h.update(Path(path).read_bytes())
    return h.hexdigest()
def training_rows(contract_path,ocr_path):
    contracts=csvrows(contract_path); docs=csvrows(ocr_path); counties=county_index()
    by={}
    for d in docs:
        key=d['ContractID']
        if key in by: raise ValueError('Duplicate OCR ContractID: '+key)
        if not d['ExtractedText'].strip() or not 0<=float(d['OCRConfidence'])<=1 or int(d['PageCount'])<1: raise ValueError('Invalid OCR '+key)
        by[key]=d
    ids=[r['ContractID'] for r in contracts]
    if len(ids)!=len(set(ids)) or set(ids)!=set(by): raise ValueError('Training contract/OCR keys must be unique and match')
    out=[]
    for r in contracts:
        if r['ClaimOccurred'] not in ('0','1'): raise ValueError('Invalid label')
        out.append(enrich(r|by[r['ContractID']],counties))
    return out
def auc(y,p):
    # pairwise rank statistic with average ranks for ties
    order=np.argsort(p); s=0.; j=0
    while j<len(order):
        k=j+1
        while k<len(order) and p[order[k]]==p[order[j]]: k+=1
        s+=y[order[j:k]].sum()*(j+1+k)/2; j=k
    pos=y.sum(); neg=len(y)-pos
    return float((s-pos*(pos+1)/2)/(pos*neg))
def retrain(contract_path,ocr_path,old):
    rows=training_rows(contract_path,ocr_path)
    X=np.vstack([features(r,old) for r in rows]); y=np.array([int(r['ClaimOccurred']) for r in rows])
    test=np.array([int(hashlib.sha256(r['ContractID'].encode()).hexdigest()[:8],16)%10<3 for r in rows])
    if len(y)<100 or min(y[test].sum(),(1-y[test]).sum(),y[~test].sum(),(1-y[~test]).sum())<10: raise ValueError('Insufficient labeled data')
    a,b=X[~test],y[~test]; w=np.zeros(X.shape[1]); c=0.
    # L2-regularized logistic regression, fixed Part III feature transform, deterministic Adam.
    mw=np.zeros_like(w); vw=np.zeros_like(w); mc=vc=0.
    for i in range(1,251):
        e=sigmoid(a@w+c)-b; gw=a.T@e/len(a)+w/len(a); gc=e.mean()
        mw=.9*mw+.1*gw; vw=.999*vw+.001*gw**2; mc=.9*mc+.1*gc; vc=.999*vc+.001*gc**2
        w-=.03*(mw/(1-.9**i))/(np.sqrt(vw/(1-.999**i))+1e-8)
        c-=.03*(mc/(1-.9**i))/(math.sqrt(vc/(1-.999**i))+1e-8)
    pred=sigmoid(X[test]@w+c); oldp=sigmoid(X[test]@np.asarray(old['weights'])+old['intercept'])
    cut=float(np.quantile(pred,.9)); flags=pred>=cut
    metric={'rows':len(y),'train':int((~test).sum()),'test':int(test.sum()),'roc_auc':auc(y[test],pred),'parent_reference_auc':auc(y[test],oldp),'precision_top10':float(y[test][flags].mean()),'recall_top10':float(y[test][flags].sum()/y[test].sum())}
    genders=np.array([r['Gender'] for r in rows])[test]
    metric['review_rate_by_gender']={g:float(flags[genders==g].mean()) for g in sorted(set(genders))}
    # The inherited transform and original model may have seen held-out rows; metrics are demo diagnostics, not independent validation.
    fp=fingerprint([contract_path,ocr_path])
    result=dict(old,version='uw-risk-p4-'+fp[:12],weights=w.tolist(),intercept=float(c),review_cutoff=cut,source='Part III transform; Part IV refit of logistic coefficients on labeled source',training_fingerprint=fp,metrics=metric)
    return result
