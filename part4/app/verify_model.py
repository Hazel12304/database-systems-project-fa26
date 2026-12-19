import csv, json, sys
from pathlib import Path
from model import *
rows=training_rows(PART3/'data'/'contract_sample.csv',PART3/'data'/'document_ocr.csv')
m=load_model(); refs={r['contractid']:float(r['risk_score']) for r in csvrows(PART3/'results'/'contract_scores.csv')}
errs=[abs(score(r,m)-refs[r['ContractID']]) for r in rows]
report={'rows':len(rows),'maximum_absolute_error_vs_rounded_part3_scores':max(errs),'errors_within_0.000051':sum(e<=.000051 for e in errs),'model':m['version']}
print(json.dumps(report,indent=2)); (ROOT/'evidence'/'model_parity.json').write_text(json.dumps(report,indent=2))
assert max(errs)<=.000051
