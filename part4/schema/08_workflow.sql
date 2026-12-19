-- Part IV additive migration - run against the existing Part II/III ODS.
CREATE TABLE IF NOT EXISTS p4_model (
 version TEXT PRIMARY KEY, cutoff REAL NOT NULL, source_hash TEXT NOT NULL,
 model_json TEXT NOT NULL, metrics_json TEXT NOT NULL, created_at TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('ACTIVE','RETIRED','REJECTED'))
);
CREATE TABLE IF NOT EXISTS p4_input (
 contractid BIGINT PRIMARY KEY REFERENCES Contract(ContractID),
 age INTEGER NOT NULL CHECK(age BETWEEN 18 AND 90),
 gender TEXT NOT NULL CHECK(gender IN ('F','M')), countyfips CHAR(5) NOT NULL REFERENCES County(CountyFIPS),
 documentid BIGINT NOT NULL REFERENCES Document(DocumentID),
 account_type TEXT NOT NULL, page_count INTEGER NOT NULL CHECK(page_count>0),
 confidence REAL NOT NULL CHECK(confidence BETWEEN 0 AND 1)
);
CREATE TABLE IF NOT EXISTS p4_score (
 scoreid BIGINT PRIMARY KEY, contractid BIGINT NOT NULL REFERENCES Contract(ContractID),
 documentid BIGINT NOT NULL REFERENCES Document(DocumentID),
 modelversion TEXT NOT NULL REFERENCES p4_model(version),
 risk_score REAL NOT NULL CHECK(risk_score BETWEEN 0 AND 1),
 review_flag INTEGER NOT NULL CHECK(review_flag IN (0,1)),
 cutoff REAL NOT NULL, scored_at TEXT NOT NULL,
 UNIQUE(contractid,documentid,modelversion)
);
CREATE TABLE IF NOT EXISTS p4_audit (
 auditid BIGINT PRIMARY KEY, contractid BIGINT REFERENCES Contract(ContractID),
 event TEXT NOT NULL, actor TEXT NOT NULL, detail TEXT NOT NULL, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS p4_pipeline (
 source_hash TEXT PRIMARY KEY, modelversion TEXT NOT NULL REFERENCES p4_model(version),
 status TEXT NOT NULL, checked_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_p4_score_contract ON p4_score(contractid,scoreid DESC);
CREATE INDEX IF NOT EXISTS ix_p4_score_queue ON p4_score(review_flag,contractid,scoreid DESC);
CREATE INDEX IF NOT EXISTS ix_p4_contract_status ON Contract(Status,QuoteDate);
CREATE INDEX IF NOT EXISTS ix_p4_document_contract ON Document(ContractID);
CREATE INDEX IF NOT EXISTS ix_p4_benefit_contract ON ContractBenefit(ContractID);
CREATE INDEX IF NOT EXISTS ix_p4_premium_benefit ON ContractPremium(BenefitID);

CREATE INDEX IF NOT EXISTS ix_p4_obs_county_year ON IndicatorObservation(CountyFIPS,DataYear);

CREATE UNIQUE INDEX IF NOT EXISTS ix_p4_one_active_model ON p4_model(state) WHERE state='ACTIVE';
