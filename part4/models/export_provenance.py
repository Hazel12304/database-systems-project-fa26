"""Recreate the portable JSON from the trusted Part III fitted model.
Optional: install joblib and the matching scikit-learn version shown in JSON.
Only load a pickle from your own trusted project.
"""
import json
from pathlib import Path
import joblib
ROOT=Path(__file__).resolve().parents[1]
d=joblib.load(ROOT.parent/'part3/ml/models/underwriting_model.pkl')
ct,lr=[x[1] for x in d['model'].steps]
s=ct.transformers_[0][1].steps[0][1]
enc=ct.transformers_[1][1]
vec=ct.transformers_[2][1]
doc=ct.transformers_[3][1]
o={'version':d['version'],'review_cutoff':d['review_cutoff'],'numeric':ct.transformers_[0][2],'numeric_mean':s.mean_.tolist(),'numeric_scale':s.scale_.tolist(),'categories':ct.transformers_[1][2],'category_values':[x.tolist() for x in enc.categories_],'vocabulary':{str(k):int(v) for k,v in vec.vocabulary_.items()},'idf':vec._tfidf.idf_.tolist(),'doc_numeric':ct.transformers_[3][2],'doc_mean':doc.mean_.tolist(),'doc_scale':doc.scale_.tolist(),'weights':lr.coef_[0].tolist(),'intercept':float(lr.intercept_[0]),'source':'Part III original joblib model; portable parameter export','sklearn_version':'1.9.1'}
(ROOT/'models/part3_original.json').write_text(json.dumps(o,indent=2),encoding='utf-8')
