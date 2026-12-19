-- =====================================================================
-- Project Part 2: Optimized hybrid logical schema (PostgreSQL 16)
-- Starts from the Part 1 conceptual model (20 entities) and applies:
--   N1-N4  normalization steps (3NF / BCNF)
--   O1     composite FK for a Part 1 textual rule
--   H1-H3  hybrid extensions linking structured data to the data lake
-- Section markers below refer to the report (Section 3).
-- =====================================================================

-- ---------------------------------------------------------------------
-- N1. Geographic reference data (removes Zip -> City, State transitive
--     dependency from Party, Account, BillingAccount; provides the
--     county key used to join external health data in the data lake)
-- ---------------------------------------------------------------------
CREATE TABLE StateRef (
    StateCode   CHAR(2)      PRIMARY KEY,
    StateName   VARCHAR(50)  NOT NULL,
    StateFIPS   CHAR(2)      NOT NULL UNIQUE
);

CREATE TABLE County (
    CountyFIPS  CHAR(5)      PRIMARY KEY,               -- state FIPS + county FIPS
    CountyName  VARCHAR(100) NOT NULL,
    StateCode   CHAR(2)      NOT NULL REFERENCES StateRef(StateCode)
);

CREATE TABLE ZipCode (
    Zip               CHAR(5)     PRIMARY KEY,
    City              VARCHAR(50),                         -- not in the Census ZCTA file; filled from USPS data later
    StateCode         CHAR(2)     NOT NULL REFERENCES StateRef(StateCode),
    PrimaryCountyFIPS CHAR(5)     NOT NULL REFERENCES County(CountyFIPS)
);

-- ---------------------------------------------------------------------
-- Parties
-- ---------------------------------------------------------------------
CREATE TABLE Party (
    PartyID            BIGINT       PRIMARY KEY,
    PartyType          VARCHAR(20)  NOT NULL CHECK (PartyType IN ('Person','Trust','Organization')),
    LastName           VARCHAR(50),
    FirstName          VARCHAR(50),
    MiddleInitial      CHAR(1),
    Suffix             VARCHAR(10),
    DOB                DATE,
    OrgName            VARCHAR(100),
    Gender             CHAR(1),
    SSN_TIN            VARCHAR(20)  NOT NULL,
    TINType            VARCHAR(10)  NOT NULL CHECK (TINType IN ('SSN','EIN')),
    Email              VARCHAR(100),
    Phone              VARCHAR(20),
    Address            VARCHAR(100),
    Zip                CHAR(5)      REFERENCES ZipCode(Zip),          -- N1
    PreferredLanguage  VARCHAR(20),
    CONSTRAINT UK_Party_TIN UNIQUE (TINType, SSN_TIN),
    CONSTRAINT CK_Party_Name CHECK (
        (PartyType = 'Person' AND LastName IS NOT NULL AND FirstName IS NOT NULL) OR
        (PartyType <> 'Person' AND OrgName IS NOT NULL))
);

CREATE TABLE PartyRelation (
    PartyID         BIGINT       NOT NULL REFERENCES Party(PartyID),
    RelatedPartyID  BIGINT       NOT NULL REFERENCES Party(PartyID),
    RelationType    VARCHAR(20)  NOT NULL CHECK (RelationType IN ('Spouse','Child','Parent','Recruiter','Broker','CommissionHeir')),
    StartDate       DATE         NOT NULL,
    EndDate         DATE,
    SharePercent    NUMERIC(5,2) CHECK (SharePercent > 0 AND SharePercent <= 100),
    PRIMARY KEY (PartyID, RelatedPartyID, RelationType, StartDate),
    CONSTRAINT CK_PR_Self  CHECK (PartyID <> RelatedPartyID),
    CONSTRAINT CK_PR_Heir  CHECK (RelationType <> 'CommissionHeir' OR SharePercent IS NOT NULL)
);

-- ---------------------------------------------------------------------
-- Sales organization
-- ---------------------------------------------------------------------
-- N2. License split out of WritingNumber: license attributes depend on
--     (LicenseState, LicenseNumber), not on WritingNumberID (3NF).
CREATE TABLE License (
    LicenseID              BIGINT       PRIMARY KEY,
    PartyID                BIGINT       NOT NULL REFERENCES Party(PartyID),
    LicenseState           CHAR(2)      NOT NULL REFERENCES StateRef(StateCode),
    LicenseNumber          VARCHAR(30)  NOT NULL,
    LineOfBusiness         VARCHAR(10)  NOT NULL CHECK (LineOfBusiness IN ('Life','AH','Flex')),
    IssuingDOI             VARCHAR(100),
    IssueDate              DATE,
    ExpirationDate         DATE,
    CONSTRAINT UK_License UNIQUE (LicenseState, LicenseNumber, LineOfBusiness)
);

CREATE TABLE WritingNumber (
    WritingNumberID  BIGINT       PRIMARY KEY,
    LicenseID        BIGINT       NOT NULL REFERENCES License(LicenseID),   -- N2 (PartyID now derived via License)
    CompanyCode      VARCHAR(5)   NOT NULL CHECK (CompanyCode IN ('COL','NY')),
    WritingNumber    VARCHAR(20)  NOT NULL,
    IssueDate        DATE,
    Status           VARCHAR(20),
    TerminationDate  DATE,
    CONSTRAINT UK_WritingNumber UNIQUE (CompanyCode, WritingNumber)
);

CREATE TABLE SalesUnit (
    UnitID        BIGINT       PRIMARY KEY,
    UnitType      VARCHAR(20)  NOT NULL CHECK (UnitType IN ('Territory','StateOperation','StateOpDivision','Region','District')),
    UnitName      VARCHAR(100) NOT NULL,
    StateCode     CHAR(2)      REFERENCES StateRef(StateCode),
    ParentUnitID  BIGINT       REFERENCES SalesUnit(UnitID),
    StartDate     DATE         NOT NULL,
    EndDate       DATE,
    CONSTRAINT CK_SU_Self CHECK (ParentUnitID IS NULL OR ParentUnitID <> UnitID)
);

CREATE TABLE AgentContract (
    AgentContractID        BIGINT       PRIMARY KEY,
    SitCode                VARCHAR(20)  NOT NULL UNIQUE,
    WritingNumberID        BIGINT       NOT NULL REFERENCES WritingNumber(WritingNumberID),
    ContractType           VARCHAR(10)  NOT NULL CHECK (ContractType IN ('Primary','SideDeal')),
    Level                  VARCHAR(10)  NOT NULL CHECK (Level IN ('Agent','DSC','RSC','SSC','TD')),
    UnitID                 BIGINT       REFERENCES SalesUnit(UnitID),
    ParentAgentContractID  BIGINT       REFERENCES AgentContract(AgentContractID),
    CommissionRate         NUMERIC(5,4),
    StartDate              DATE         NOT NULL,
    EndDate                DATE,
    CONSTRAINT CK_AC_Self CHECK (ParentAgentContractID IS NULL OR ParentAgentContractID <> AgentContractID)
);

CREATE TABLE Contest (
    ContestID      BIGINT        PRIMARY KEY,
    ContestName    VARCHAR(100)  NOT NULL,
    SponsorUnitID  BIGINT        NOT NULL REFERENCES SalesUnit(UnitID),
    ScoredLevel    VARCHAR(20),
    Criteria       VARCHAR(200),
    Threshold      NUMERIC(12,2),
    Prize          VARCHAR(100),
    PrizeAmount    NUMERIC(12,2),
    StartDate      DATE          NOT NULL,
    EndDate        DATE
);

-- ---------------------------------------------------------------------
-- Group accounts and billing
-- ---------------------------------------------------------------------
CREATE TABLE Account (
    AccountID          BIGINT       PRIMARY KEY,
    CompanyCode        VARCHAR(5)   NOT NULL CHECK (CompanyCode IN ('COL','NY')),
    AccountName        VARCHAR(100) NOT NULL,
    Address            VARCHAR(100) NOT NULL,
    Zip                CHAR(5)      NOT NULL REFERENCES ZipCode(Zip),      -- N1
    TaxIDNumber        VARCHAR(20),
    IndustryCode       VARCHAR(10),
    NumberOfEmployees  INTEGER      CHECK (NumberOfEmployees >= 0),
    ActivityStatus     VARCHAR(20),
    PlanYearStartDate  DATE,
    PlanYearEndDate    DATE,
    CONSTRAINT UK_Account UNIQUE (CompanyCode, AccountName, Address, Zip)
);

CREATE TABLE AccountAlias (
    AliasSource       VARCHAR(20)  NOT NULL CHECK (AliasSource IN ('GM_COLUMBUS','GM_NEWYORK','FLEX')),
    AliasID           VARCHAR(30)  NOT NULL,
    AccountID         BIGINT       NOT NULL REFERENCES Account(AccountID),
    AliasName         VARCHAR(100),
    AliasAddress      VARCHAR(100),
    AliasCity         VARCHAR(50),        -- kept as captured: legacy values are not normalized on purpose
    AliasState        CHAR(2),
    AliasZip          VARCHAR(10),
    AliasCompanyCode  VARCHAR(5),
    LoadDate          DATE,
    ReviewStatus      VARCHAR(20)  CHECK (ReviewStatus IN ('Pending','Confirmed','Rejected')),
    ReviewDate        DATE,
    PRIMARY KEY (AliasSource, AliasID)
);

CREATE TABLE AccountRelation (
    AccountID        BIGINT       NOT NULL REFERENCES Account(AccountID),
    MasterAccountID  BIGINT       NOT NULL REFERENCES Account(AccountID),
    RelationType     VARCHAR(20)  NOT NULL CHECK (RelationType IN ('GroupMaster','FlexMaster')),
    StartDate        DATE,
    EndDate          DATE,
    PRIMARY KEY (AccountID, MasterAccountID, RelationType),
    CONSTRAINT CK_AR_Self CHECK (AccountID <> MasterAccountID)
);

CREATE TABLE AccountParty (
    AccountID       BIGINT       NOT NULL REFERENCES Account(AccountID),
    PartyID         BIGINT       NOT NULL REFERENCES Party(PartyID),
    Role            VARCHAR(10)  NOT NULL CHECK (Role IN ('Employee','Admin')),
    StartDate       DATE         NOT NULL,
    EndDate         DATE,
    LineOfBusiness  VARCHAR(10)  CHECK (LineOfBusiness IN ('Life','AH','Flex')),
    EmployeeType    VARCHAR(10)  CHECK (EmployeeType IN ('Salaried','Hourly')),
    Department      VARCHAR(50),
    PRIMARY KEY (AccountID, PartyID, Role, StartDate)
);

CREATE TABLE BillingAccount (
    BillingAccountID   BIGINT       PRIMARY KEY,
    BillingName        VARCHAR(100) NOT NULL,
    BillingAddress     VARCHAR(100) NOT NULL,
    Zip                CHAR(5)      NOT NULL REFERENCES ZipCode(Zip),      -- N1
    BillingPhone       VARCHAR(20),
    OnlineBillingFlag  BOOLEAN      NOT NULL DEFAULT FALSE,
    ActivityStatus     VARCHAR(20)
);

CREATE TABLE Account_BillingAccount (
    AccountID         BIGINT       NOT NULL REFERENCES Account(AccountID),
    BillingAccountID  BIGINT       NOT NULL REFERENCES BillingAccount(BillingAccountID),
    LineOfBusiness    VARCHAR(10)  NOT NULL CHECK (LineOfBusiness IN ('Life','AH','Flex')),
    StartDate         DATE         NOT NULL,
    EmployeeType      VARCHAR(10)  CHECK (EmployeeType IN ('Salaried','Hourly')),
    BillingFrequency  VARCHAR(20),
    GracePeriodDays   INTEGER      CHECK (GracePeriodDays >= 0),
    EndDate           DATE,
    PRIMARY KEY (AccountID, BillingAccountID, LineOfBusiness, StartDate)
);

CREATE TABLE AccountAgent (
    AccountID        BIGINT       NOT NULL REFERENCES Account(AccountID),
    AgentContractID  BIGINT       NOT NULL REFERENCES AgentContract(AgentContractID),
    Role             VARCHAR(20)  NOT NULL CHECK (Role IN ('OriginalServicing','Servicing','Assisting','Broker')),
    StartDate        DATE         NOT NULL,
    EndDate          DATE,
    LastServiceDate  DATE,
    PRIMARY KEY (AccountID, AgentContractID, Role, StartDate)
);

-- ---------------------------------------------------------------------
-- H1. External data catalog and lineage (metadata of the data lake)
-- ---------------------------------------------------------------------
CREATE TABLE DataSource (
    SourceID          VARCHAR(30)  PRIMARY KEY,           -- e.g. CDC_PLACES
    SourceName        VARCHAR(150) NOT NULL,
    Publisher         VARCHAR(100) NOT NULL,
    HomepageURL       VARCHAR(300),
    LicenseTerms      VARCHAR(100),
    RefreshFrequency  VARCHAR(20)  CHECK (RefreshFrequency IN ('Daily','Weekly','Monthly','Quarterly','Annual','Ad hoc'))
);

CREATE TABLE Dataset (
    DatasetID        BIGINT       PRIMARY KEY,
    SourceID         VARCHAR(30)  NOT NULL REFERENCES DataSource(SourceID),
    DatasetName      VARCHAR(150) NOT NULL,
    DataKind         VARCHAR(15)  NOT NULL CHECK (DataKind IN ('Structured','SemiStructured','Unstructured')),
    FileFormat       VARCHAR(20)  NOT NULL,                -- CSV, XPT, JSON, PDF, HTML, Parquet ...
    LakeZone         VARCHAR(10)  NOT NULL CHECK (LakeZone IN ('raw','cleansed','curated')),
    StorageURI       VARCHAR(500) NOT NULL,                -- abfss://... or lake/raw/... path
    GeoGrain         VARCHAR(20),                          -- Nation, State, County, ZIP, Individual
    TimeGrain        VARCHAR(20),
    IngestedAt       TIMESTAMP    NOT NULL,
    RecordCount      BIGINT,
    SHA256           CHAR(64),
    ParentDatasetID  BIGINT       REFERENCES Dataset(DatasetID),   -- lineage: raw -> cleansed -> curated
    QualityStatus    VARCHAR(15)  CHECK (QualityStatus IN ('Unchecked','Passed','Warning','Failed')),
    CONSTRAINT UK_Dataset UNIQUE (StorageURI)
);

-- ---------------------------------------------------------------------
-- H2. Chronic-disease knowledge model (factors from the Part 2 diagram)
-- ---------------------------------------------------------------------
CREATE TABLE ChronicDisease (
    DiseaseCode   VARCHAR(10)  PRIMARY KEY,               -- CVD, DIAB, OBES, CANC, CRD, HLIP
    DiseaseName   VARCHAR(100) NOT NULL,
    ICD10Range    VARCHAR(50)
);

CREATE TABLE RiskFactor (
    RiskFactorCode  VARCHAR(20)  PRIMARY KEY,              -- SMOKING, INACTIVITY, AGE, URBANIZATION ...
    FactorName      VARCHAR(100) NOT NULL,
    FactorCategory  VARCHAR(25)  NOT NULL CHECK (FactorCategory IN ('Changeable','Unchangeable','HardToChange','SocialEnvironmental','Other'))  -- HardToChange = sub-group of Unchangeable in the assignment diagram
);

CREATE TABLE HealthIndicator (
    IndicatorID     VARCHAR(30)  PRIMARY KEY,              -- e.g. PLACES_CSMOKING
    IndicatorName   VARCHAR(200) NOT NULL,
    Unit            VARCHAR(30)  NOT NULL,                 -- percent, rate per 100k, AQI ...
    RiskFactorCode  VARCHAR(20)  REFERENCES RiskFactor(RiskFactorCode),   -- what the indicator measures
    DiseaseCode     VARCHAR(10)  REFERENCES ChronicDisease(DiseaseCode),  -- or which outcome it measures
    DatasetID       BIGINT       NOT NULL REFERENCES Dataset(DatasetID),
    CONSTRAINT CK_HI_Target CHECK (RiskFactorCode IS NOT NULL OR DiseaseCode IS NOT NULL)
);

-- Curated (gold-zone) county-year facts loaded from the lake
CREATE TABLE IndicatorObservation (
    IndicatorID   VARCHAR(30)  NOT NULL REFERENCES HealthIndicator(IndicatorID),
    CountyFIPS    CHAR(5)      NOT NULL REFERENCES County(CountyFIPS),
    DataYear      SMALLINT     NOT NULL,
    Value         NUMERIC(12,4) NOT NULL,
    LowCI         NUMERIC(12,4),
    HighCI        NUMERIC(12,4),
    DatasetID     BIGINT       NOT NULL REFERENCES Dataset(DatasetID),       -- lineage of each value
    PRIMARY KEY (IndicatorID, CountyFIPS, DataYear)
);

-- ---------------------------------------------------------------------
-- Products and contracts
-- ---------------------------------------------------------------------
CREATE TABLE Product (
    ProductID       BIGINT        PRIMARY KEY,
    LineOfBusiness  VARCHAR(10)   NOT NULL CHECK (LineOfBusiness IN ('Life','AH','Flex')),
    ProductType     VARCHAR(10)   NOT NULL CHECK (ProductType IN ('Plan','Rider')),
    BaseProductID   BIGINT        REFERENCES Product(ProductID),
    PlanCode        VARCHAR(20)   NOT NULL UNIQUE,
    ProductName     VARCHAR(100),
    BaseAnnualRate  NUMERIC(12,2),
    EffectiveDate   DATE,
    CONSTRAINT CK_Prod_Rider CHECK ((ProductType = 'Rider') = (BaseProductID IS NOT NULL))
);

CREATE TABLE Contract (
    ContractID        BIGINT        PRIMARY KEY,
    ContractNumber    VARCHAR(30)   NOT NULL UNIQUE,
    CompanyCode       VARCHAR(5)    NOT NULL CHECK (CompanyCode IN ('COL','NY')),
    ProductID         BIGINT        NOT NULL REFERENCES Product(ProductID),
    AccountID         BIGINT        REFERENCES Account(AccountID),
    BillingAccountID  BIGINT        NOT NULL REFERENCES BillingAccount(BillingAccountID),
    -- N3: ContractType removed (it equals Product.LineOfBusiness of the base plan)
    Status            VARCHAR(20)   NOT NULL CHECK (Status IN ('Quoted','Bound','InForce','Lapsed','Terminated')),
    StatusDate        DATE,
    QuoteDate         DATE,
    IssueDate         DATE,
    PaymentMode       VARCHAR(20),
    CashValue         NUMERIC(14,2)
);

CREATE TABLE ContractBenefit (
    BenefitID       BIGINT        PRIMARY KEY,
    ContractID      BIGINT        NOT NULL REFERENCES Contract(ContractID),
    ProductID       BIGINT        NOT NULL REFERENCES Product(ProductID),
    CoverageAmount  NUMERIC(14,2),
    EffectiveDate   DATE          NOT NULL,
    EndDate         DATE,
    CONSTRAINT CK_CB_Dates CHECK (EndDate IS NULL OR EndDate >= EffectiveDate),
    CONSTRAINT UK_CB_Contract UNIQUE (BenefitID, ContractID)        -- target of the composite FK below (O1)
);

CREATE TABLE ContractPremium (
    PremiumID               BIGINT        PRIMARY KEY,
    BenefitID               BIGINT        NOT NULL REFERENCES ContractBenefit(BenefitID),
    SellingAgentContractID  BIGINT        NOT NULL REFERENCES AgentContract(AgentContractID),
    AnnualizedPremium       NUMERIC(12,2) NOT NULL CHECK (AnnualizedPremium >= 0),
    CommissionRate          NUMERIC(5,4),   -- N4: snapshot of the rate at sale time (time-variant fact, not a 3NF violation)
    AppSignDate             DATE          NOT NULL,
    ProcessDate             DATE
);

CREATE TABLE ContractParty (
    ContractPartyID  BIGINT        PRIMARY KEY,
    ContractID       BIGINT        NOT NULL REFERENCES Contract(ContractID),
    BenefitID        BIGINT,
    PartyID          BIGINT        NOT NULL REFERENCES Party(PartyID),
    Role             VARCHAR(20)   NOT NULL CHECK (Role IN ('Owner','Payer','Insured','Covered','Beneficiary')),
    SharePercent     NUMERIC(5,2),
    StartDate        DATE,
    EndDate          DATE,
    CONSTRAINT UK_ContractParty UNIQUE (ContractID, BenefitID, PartyID, Role),
    -- O1: a benefit-level role must point to a benefit of the SAME contract (was a textual rule in Part 1)
    CONSTRAINT FK_CP_BenefitSameContract FOREIGN KEY (BenefitID, ContractID) REFERENCES ContractBenefit(BenefitID, ContractID),
    CONSTRAINT CK_ContractParty_Role CHECK (
        (BenefitID IS NULL     AND Role IN ('Owner','Payer','Insured')) OR
        (BenefitID IS NOT NULL AND Role IN ('Covered','Beneficiary')))
);

CREATE TABLE Invoice (
    InvoiceID         BIGINT        PRIMARY KEY,
    InvoiceNumber     VARCHAR(30)   NOT NULL UNIQUE,
    BillingAccountID  BIGINT        NOT NULL REFERENCES BillingAccount(BillingAccountID),
    PeriodStart       DATE          NOT NULL,
    PeriodEnd         DATE          NOT NULL,
    RunDate           DATE,
    DueDate           DATE,
    TotalAmount       NUMERIC(14,2),
    PaidDate          DATE,
    PaidAmount        NUMERIC(14,2),
    PaymentMethod     VARCHAR(20),
    Status            VARCHAR(20),
    CONSTRAINT CK_Inv_Period CHECK (PeriodEnd >= PeriodStart)
);

CREATE TABLE Claim (
    ClaimID          BIGINT        PRIMARY KEY,
    ClaimNumber      VARCHAR(30)   NOT NULL UNIQUE,
    BenefitID        BIGINT        NOT NULL REFERENCES ContractBenefit(BenefitID),
    ClaimantPartyID  BIGINT        NOT NULL REFERENCES Party(PartyID),
    InsuredPartyID   BIGINT        NOT NULL REFERENCES Party(PartyID),
    DiseaseCode      VARCHAR(10)   REFERENCES ChronicDisease(DiseaseCode),   -- H2: diagnosis category stated on the claim form
    ClaimDate        DATE          NOT NULL,
    ClaimedAmount    NUMERIC(14,2),
    Status           VARCHAR(20),
    SettlementDate   DATE,
    SettledAmount    NUMERIC(14,2)
);

-- ---------------------------------------------------------------------
-- H3. Unstructured documents stored in the lake, referenced from the RDBMS
-- ---------------------------------------------------------------------
CREATE TABLE Document (
    DocumentID         BIGINT        PRIMARY KEY,
    DocumentType       VARCHAR(30)   NOT NULL CHECK (DocumentType IN ('ClaimForm','MedicalRecord','UnderwritingQuestionnaire','IDCard','Correspondence','Other')),
    StorageURI         VARCHAR(500)  NOT NULL UNIQUE,       -- blob path in the lake 'documents' container
    MimeType           VARCHAR(100)  NOT NULL,
    SHA256             CHAR(64)      NOT NULL,
    SizeBytes          BIGINT,
    CapturedAt         TIMESTAMP     NOT NULL,
    Sensitivity        VARCHAR(15)   NOT NULL CHECK (Sensitivity IN ('Public','Internal','Confidential','PHI')),
    RetentionUntil     DATE,
    ExtractedMetadata  JSONB,                               -- OCR text summary, entities, page count
    ClaimID            BIGINT        REFERENCES Claim(ClaimID),
    ContractID         BIGINT        REFERENCES Contract(ContractID),
    PartyID            BIGINT        REFERENCES Party(PartyID),
    CONSTRAINT CK_Doc_Owner CHECK (ClaimID IS NOT NULL OR ContractID IS NOT NULL OR PartyID IS NOT NULL)
);
