# Partner RAG Consolidation - Deployment Checklist

**Complete end-to-end partner deduplication system ready for production**

Generated: 2026-01-06
Status: ✅ Ready for deployment

---

## 📦 What You Have

### 1. Extracted Queries ✅
```
From: PartnersDuplication.pbix (Power BI Service)
Extracted: 5 SQL queries from TS_PARTNER_PROFILE_WORKPLAN_VW
- ExistingDups (existing duplicates)
- Count of duplicates over time (timeline)
- Query1 (recent partners, last 2 days)
- AllActiveNew (all active/new/proposed)
- UserList (user lookup table)
```

### 2. Semantic Similarity RAG ✅
```
Location: lib/partner_consolidation_rag.py
Features:
  ✓ Semantic embedding (MiniLM-L6-v2)
  ✓ Fuzzy string matching (FuzzyWuzzy)
  ✓ Exact field matching (tax_id, email, trace_id)
  ✓ Hybrid scoring (60% semantic + 40% fuzzy)
  ✓ Confidence thresholds (auto-consolidate >= 85%)
  ✓ JSON export for ADF/SQL
```

### 3. Neo4j GraphRAG ✅
```
Location: lib/partner_consolidation_neo4j.py
Features:
  ✓ Graph schema (Partner, Consolidation, SIMILAR_TO)
  ✓ Cypher query patterns
  ✓ Audit trail tracking
  ✓ Approval workflow
  ✓ Historical consolidation tracking
```

### 4. SQL Consolidation Pipeline ✅
```
Location: sql/partner_consolidation_adf.sql
Features:
  ✓ Field merging logic
  ✓ Relationship redirection
  ✓ Duplicate archival
  ✓ Audit logging
  ✓ Error handling & rollback
```

### 5. Azure Data Factory (ADF) ✅
```
Pipelines:
  ✓ CopyPartnerDuplicationToAzure
  ✓ PartnerConsolidationRAGPipeline (E2E)
Linked Services:
  ✓ TlinkProdOnPremSQL (Integration Runtime)
  ✓ AzureBlobStorageRAGSource
Datasets: 4
  ✓ Source: SQL Server view
  ✓ Sink: Azure Blob (JSON)
  ✓ Staging: SQL consolidation table
```

### 6. Documentation ✅
```
docs/PARTNER_CONSOLIDATION_RAG.md
  - Architecture & use cases
  - Python API
  - Neo4j schema & queries
  - Performance tuning

docs/ADF_SETUP_PARTNER_RAG.md
  - Step-by-step ADF config
  - Self-Hosted IR setup
  - Troubleshooting guide

PARTNER_RAG_QUICKSTART.md
  - 30-second overview
  - File locations
  - Common commands

adf/PARTNER_DUPLICATION_QUERIES.md
  - All 5 extracted queries
  - ADF-ready SQL
  - Performance tuning
```

### 7. CLI Tools ✅
```
Location: tools/partner_consolidation_runner.py
Commands:
  ✓ find-duplicates
  ✓ ingest-graphrag
  ✓ export-adf-sql
  ✓ generate-report
```

---

## 🚀 Deployment Steps

### Phase 1: Infrastructure Setup (Day 1)

- [ ] **Self-Hosted Integration Runtime**
  - [ ] Download from: Data Factory → Manage → Integration Runtimes
  - [ ] Install on Windows machine with access to tpd server
  - [ ] Name: "SelfHostedIR"
  - [ ] Register in ADF portal
  - [ ] Test connection: tpd:1433
  - Docs: `docs/ADF_SETUP_PARTNER_RAG.md` (Step 1)

- [ ] **SQL Server (Tlink_prod)**
  - [ ] Run: `sql/partner_consolidation_adf.sql` (STEP 1 only)
    - Creates: PARTNER_CONSOLIDATION_MAPPING, STAGING, AUDIT tables
    - Creates: Indexes & constraints
  - [ ] Grant permissions: `GRANT SELECT, INSERT, UPDATE` to IR service account
  - Docs: `docs/ADF_SETUP_PARTNER_RAG.md` (Prerequisites section)

- [ ] **Azure Storage Account**
  - [ ] Create container: `pbi-rag-sources`
  - [ ] Create folders: `partner-duplication/`, `consolidation-plans/`, `staging/`
  - [ ] Get connection string for ADF

- [ ] **Azure Key Vault**
  - [ ] Store storage account key
  - [ ] Store SQL credentials (if not using Windows auth)
  - [ ] Update ADF Linked Services with Key Vault references

### Phase 2: ADF Import (Day 1)

- [ ] **Import Linked Services**
  - [ ] `adf/linkedServices/TlinkProdOnPremSQL.json`
  - [ ] `adf/linkedServices/AzureBlobStorageRAGSource.json`
  - Docs: `docs/ADF_SETUP_PARTNER_RAG.md` (Step 1)

- [ ] **Import Datasets**
  - [ ] `adf/datasets/PartnerDuplicationSourceDataset.json`
  - [ ] `adf/datasets/PartnerDuplicationAzureBlobSinkDataset.json`
  - [ ] `adf/datasets/PartnerConsolidationPlanDataset.json`
  - [ ] `adf/datasets/PartnerConsolidationStagingDataset.json`
  - Docs: `docs/ADF_SETUP_PARTNER_RAG.md` (Step 2)

- [ ] **Import Pipelines**
  - [ ] `adf/pipelines/CopyPartnerDuplicationToAzure.json`
  - [ ] `adf/pipelines/PartnerConsolidationRAGPipeline.json`
  - Docs: `docs/ADF_SETUP_PARTNER_RAG.md` (Step 3-5)

### Phase 3: Testing (Day 1-2)

- [ ] **Test Copy Activity**
  - [ ] Run: `CopyPartnerDuplicationToAzure` → Debug
  - [ ] Verify: Data copied to Azure Blob
  - [ ] Check: `pbi-rag-sources/partner-duplication/*.json`
  - [ ] Validate: JSON structure matches expected schema
  - Docs: `adf/PARTNER_DUPLICATION_QUERIES.md` (Testing section)

- [ ] **Test RAG Locally**
  ```bash
  python tools/partner_consolidation_runner.py find-duplicates \
    --strategy hybrid \
    --min-similarity 0.75
  ```
  - [ ] Verify: Consolidation plan generated
  - [ ] Check: Confidence scores >= 0.85 for auto-consolidate
  - Docs: `docs/PARTNER_CONSOLIDATION_RAG.md`

- [ ] **Test Neo4j Integration (Optional)**
  ```bash
  python tools/partner_consolidation_runner.py ingest-graphrag
  ```
  - [ ] Start Neo4j locally (Docker)
  - [ ] Verify: Consolidation nodes created
  - [ ] Query: Find similar partners via Cypher
  - Docs: `docs/PARTNER_CONSOLIDATION_RAG.md` (Neo4j section)

- [ ] **Test SQL Staging**
  ```bash
  python tools/partner_consolidation_runner.py export-adf-sql
  sqlcmd -S tpd -d tlink_prod -i output/partner_consolidation_adf_staging.sql
  ```
  - [ ] Verify: Data loaded to PARTNER_CONSOLIDATION_STAGING
  - [ ] Check: PARTNER_CONSOLIDATION_MAPPING populated

### Phase 4: Dry Run (Day 2)

- [ ] **Run Full Pipeline (Dry Run)**
  - [ ] ADF → Pipelines → `PartnerConsolidationRAGPipeline` → Debug
  - [ ] Parameters: `dryRun=true`
  - [ ] Monitor: Data Factory → Monitor → Pipeline runs
  - [ ] Expected duration: 10-30 minutes (depends on data size)

- [ ] **Review Results**
  - [ ] SQL: `SELECT * FROM PARTNER_CONSOLIDATION_MAPPING WHERE status='pending'`
  - [ ] Check: No duplicates in execution_notes
  - [ ] Verify: Confidence scores look reasonable

- [ ] **Approve Consolidations (Manual)**
  - [ ] Neo4j: Query pending consolidations via Cypher
  - [ ] SQL: `UPDATE PARTNER_CONSOLIDATION_MAPPING SET status='approved' WHERE consolidation_id IN (...)`
  - [ ] Or: Create approval UI/dashboard (optional)

### Phase 5: Production Run (Day 3+)

- [ ] **Execute Full Pipeline (Dry Run=False)**
  - [ ] ADF → Pipelines → `PartnerConsolidationRAGPipeline` → Debug
  - [ ] Parameters: `dryRun=false`
  - [ ] Monitor progress

- [ ] **Verify Consolidations Executed**
  - [ ] SQL: `SELECT COUNT(*) FROM PARTNER_CONSOLIDATION_MAPPING WHERE status='completed'`
  - [ ] Check: `PARTNER_CONSOLIDATION_AUDIT` for all transactions
  - [ ] Validate: Partner records merged correctly

- [ ] **Schedule for Automation**
  - [ ] ADF → Triggers → New → Schedule
  - [ ] Type: Recurring (e.g., Daily at 2:00 AM)
  - [ ] Pipeline: `PartnerConsolidationRAGPipeline`
  - [ ] Parameters: `dryRun=false`

---

## 📊 File Inventory

### Source Code
```
lib/
├── partner_consolidation_rag.py          [440 lines] ✅
├── partner_consolidation_neo4j.py        [280 lines] ✅
└── __init__.py

tools/
├── partner_consolidation_runner.py       [350 lines] ✅
└── pbi-kb.py (existing)

sql/
├── partner_consolidation_adf.sql         [350 lines] ✅
└── (other schema files)
```

### ADF Artifacts
```
adf/
├── linkedServices/
│   ├── TlinkProdOnPremSQL.json           ✅
│   └── AzureBlobStorageRAGSource.json    ✅
├── datasets/
│   ├── PartnerDuplicationSourceDataset.json
│   ├── PartnerDuplicationAzureBlobSinkDataset.json
│   ├── PartnerConsolidationPlanDataset.json
│   └── PartnerConsolidationStagingDataset.json
├── pipelines/
│   ├── CopyPartnerDuplicationToAzure.json
│   └── PartnerConsolidationRAGPipeline.json
└── PARTNER_DUPLICATION_QUERIES.md        ✅
```

### Documentation
```
docs/
├── PARTNER_CONSOLIDATION_RAG.md          [500+ lines] ✅
└── ADF_SETUP_PARTNER_RAG.md              [400+ lines] ✅

Root/
├── PARTNER_RAG_QUICKSTART.md             [300 lines] ✅
├── PARTNER_RAG_DEPLOYMENT_CHECKLIST.md   [THIS FILE]
└── (existing docs)
```

---

## 🔧 Configuration Reference

### Environment Variables (Python)
```bash
# .env file for local testing
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=pbi2025secure
AZURE_STORAGE_CONNECTION_STRING=DefaultEndpointProtocol=https;...
```

### ADF Parameters
```json
{
  "webhookUrl": "https://hook.integromat.com/xxx",
  "dryRun": true,
  "companyId": "1,2",
  "daysBack": 2
}
```

### SQL Settings
```sql
-- Consolidation threshold
DECLARE @MinConfidence FLOAT = 0.85;
-- Batch size for processing
DECLARE @BatchSize INT = 100;
-- DryRun mode
DECLARE @DryRun BIT = 0;
```

---

## ✅ Pre-Launch Checklist

- [ ] All 5 extracted queries available in `adf/PARTNER_DUPLICATION_QUERIES.md`
- [ ] ADF artifacts imported successfully
- [ ] Self-Hosted IR running and tested
- [ ] SQL tracking tables created
- [ ] Copy pipeline tested (data in Blob)
- [ ] RAG analysis tested locally
- [ ] Consolidation plan generated
- [ ] Dry run completed (dryRun=true)
- [ ] Results reviewed and approved
- [ ] Production run scheduled
- [ ] Monitoring dashboard set up
- [ ] Team trained on operations

---

## 📈 Success Metrics

**After first run:**
- [ ] Copy activity: 100% success rate, <5 min execution
- [ ] RAG analysis: Generated consolidation plan (JSON)
- [ ] Consolidations: >=80% auto-consolidated (confidence >= 0.85)
- [ ] SQL: All transactions logged in AUDIT table
- [ ] Zero errors in execution_notes

**Ongoing (weekly):**
- [ ] Count duplicates per cycle
- [ ] % auto-consolidated vs manual review
- [ ] Average confidence scores
- [ ] Failed consolidations (investigate)

---

## 🆘 Support

| Topic | Doc |
|-------|-----|
| How does it work? | `docs/PARTNER_CONSOLIDATION_RAG.md` |
| How to set up ADF? | `docs/ADF_SETUP_PARTNER_RAG.md` |
| How to run locally? | `PARTNER_RAG_QUICKSTART.md` |
| What queries are used? | `adf/PARTNER_DUPLICATION_QUERIES.md` |
| Python API reference | `lib/partner_consolidation_rag.py` docstrings |
| Neo4j queries | `lib/partner_consolidation_neo4j.py` constants |

---

## 🎓 Next Steps After Deployment

1. **Monitor first 2 weeks:** Watch consolidation accuracy
2. **Tune thresholds:** Adjust min_similarity if needed
3. **Create dashboard:** Query PARTNER_CONSOLIDATION_MAPPING regularly
4. **Document learnings:** Record false positives, business rules
5. **Scale to other duplications:** Apply same pattern to other master data

---

## 📞 Contact

- **Issues:** Check PARTNER_CONSOLIDATION_MAPPING.execution_notes
- **Questions:** See `docs/` folder
- **Bug reports:** Review logs in Azure Blob / SQL audit tables

---

**Status:** ✅ Ready for production deployment
**Last Updated:** 2026-01-06
**Maintained By:** Data Platform Team
