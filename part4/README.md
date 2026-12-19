# Part IV: PolicyFlow

**Team:** Chuwen Zhang (cz3781), Huiying Li (hl7001)  
**Course:** NYU CSCI-GA 2433 Database Systems, Fall 2026

## Run the local application

Extract the repository ZIP. At the repository root:

```powershell
python -m pip install -r part4/requirements.txt
python part4/app/server.py
```

Open http://127.0.0.1:8765 in your browser. No real customer information may be entered. The first startup copies the original Part II SQLite ODS to part4/runtime/ods.sqlite, seeds two clearly labeled demo products and a demo agent, and records the original Part III model. The original seed is never modified.

1. Create a quote using the pre-populated synthetic example. The contract, benefit, premium, parties, document metadata, score, model version and audit are committed in one DB transaction.
2. Save an updated OCR document; a new version and score are retained. A score is a review recommendation only.
3. Enter a human review rationale, click Bind, then enter a customer confirmation rationale and click Issue.
4. View the queue and model registry. Open a quoted contract to see historical scores and audit trail.
5. To demonstrate retraining, first leave at least one quote in Quoted state; change one OCR text field in part4/runtime/training/document_ocr.csv, retaining keys, labels, and CSV structure. The monitor checks every 60 seconds; use the Model Registry's check button for immediate processing. Updating unlabeled quote text rescales only that quote; changing labeled OCR training data rebuilds the classifier. Failed validation keeps the prior model. This is a classroom sandbox, not an insurance decisioning tool.

On Windows, if python is not recognized, use py. The dependency is NumPy; it may be installed in an existing Python environment. The server binds loopback, without Internet exposure. Press Ctrl+C to stop.

## Reproduce verification

```powershell
python part4/app/verify_model.py
python part4/tests/integration.py
python part4/tests/http_routes.py
```

The parity script checks all 12,000 Part III scores; the integration test makes a new isolated ODS instance, tests document revisions, state transitions, rollback, training source fingerprint, activation, rescore, invalid training and FK integrity; it also measures query plans. Evidence snapshots (HTML) are generated directly from the server's rendering functions against actual test DB rows. PNGs are Chromium renders of those real snapshots; browser loopback was blocked by the execution environment, so the screenshots do not represent a live browser POST sequence. The separate in-memory transport check exercises actual HTTP request parsing and all workflow endpoints without a network socket. Run the application locally to exercise the HTTP routes.

## Optional PostgreSQL / Supabase path (not verified in this environment)

Use an isolated copy of the Part III deployed database (not production). The Part III scripts must have already created the full logical and physical schema and loaded curated county data. Install the optional driver and configure:

```powershell
python -m pip install "psycopg[binary]>=3.2,<4"
$env:P4_DATABASE_URL = "postgresql://USER:PASSWORD@HOST:5432/DB?sslmode=require"
python part4/app/server.py
```

The additive migration is part4/schema/08_workflow.sql. It creates only Part IV extension tables and indexes and preserves Part III tables, partitions and views. The PostgreSQL path uses psycopg parameter binding and an advisory transaction lock; validate DB roles, constraints, type compatibility, secrets and storage access in your test instance before use. The delivered evidence is for SQLite only. Do not use customer data, expose the local service publicly, or commit credentials. The prototype uses direct DB-API, not an ORM.

## Files

- app/model.py: portable Part III inference, fixed-feature logistic retraining, diagnostics.
- app/ods.py: connectivity, schema migration, transactional workflow and model registry.
- app/server.py: browser UI and recurring source monitor.
- models/part3_original.json: original fitted transform and logistic coefficients; export_provenance.py reconstructs it with joblib if matching original sklearn is installed.
- schema/08_workflow.sql: additive ODS tables and indexes.
- data/ods_seed.sqlite: untouched supplied Part II demo ODS (public data and synthetic rows).
- tests/integration.py and evidence/: reproducible tests, plans, metrics and UI render screenshots.
- ../part2 and ../part3: earlier deliverables and source assets. part1 contains the original Part I project report. Parts II and III retain the inherited model and schema.; Part II/III retain the inherited model and schema.

## Safety and limitations

The score uses age, gender and county context because the original Part III classifier used those features. It is not approved for real underwriting, rates, acceptance, denial, or legal compliance. Human review is simulated with explicit rationale, and no role authentication is implemented in this loopback sandbox. For production, authenticate roles, omit or justify sensitive attributes, conduct independent validation, fairness testing and governance approval, use encrypted storage and backups, and isolate secrets. OCR is already extracted text (no new OCR engine). The retrained transform remains the original frozen feature vocabulary/scalers; new coefficients are fitted on labeled data. Diagnostics use a deterministic split and are not independent validation because the inherited transform was fitted earlier on some overlapping rows. The model cannot handle unsupported new terms without revisiting vocabulary design.

