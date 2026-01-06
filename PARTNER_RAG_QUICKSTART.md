# Partner Consolidation RAG - Quick Start

**Copy partner data from on-prem → Azure → Run semantic RAG → Auto-consolidate duplicates**

---

## 🚀 30-Second Overview

```
1. Source Data         → TS_PARTNER_PROFILE_WORKPLAN_VW (On-prem SQL tpd)
2. Copy to Azure      → BLOB pbi-rag-sources/partner-duplication/ (JSON)
3. Run RAG            → Semantic similarity matching (MiniLM embeddings)
4. Consolidate        → Merge duplicates, archive old records
5. Track Results      → PARTNER_CONSOLIDATION_AUDIT (SQL)
```

---

## 📋 Checklist

- [ ] **Setup Self-Hosted Integration Runtime** (ADF ↔ on-prem connection)
  ```bash
  # Download from: Data Factory → Manage → Integration Runtimes
  # Install on machine with access to tpd server
  # Name it: SelfHostedIR
  ```

- [ ] **Create SQL tables** (Tlink_prod)
  ```sql
  -- Run: sql/partner_consolidation_adf.sql (STEP 1)
  ```

- [ ] **Import ADF artifacts** (5 files)
  ```
  adf/linkedServices/TlinkProdOnPremSQL.json
  adf/linkedServices/AzureBlobStorageRAGSource.json
  adf/datasets/*.json
  adf/pipelines/*.json
  ```

- [ ] **Test copy pipeline**
  ```
  ADF → Pipelines → CopyPartnerDuplicationToAzure → Debug
  ```

- [ ] **Schedule full pipeline**
  ```
  ADF → Triggers → New → Schedule daily at 2:00 AM
  Pipeline: PartnerConsolidationRAGPipeline
  ```

---

## 🔧 Files & Locations

### Source Code
| File | Purpose |
|------|---------|
| `lib/partner_consolidation_rag.py` | Semantic RAG engine |
| `lib/partner_consolidation_neo4j.py` | Neo4j GraphRAG |
| `sql/partner_consolidation_adf.sql` | SQL consolidation pipeline |
| `tools/partner_consolidation_runner.py` | CLI orchestrator |

### ADF Artifacts
```
adf/
├── linkedServices/
│   ├── TlinkProdOnPremSQL.json
│   └── AzureBlobStorageRAGSource.json
├── datasets/
│   ├── PartnerDuplicationSourceDataset.json
│   ├── PartnerDuplicationAzureBlobSinkDataset.json
│   ├── PartnerConsolidationPlanDataset.json
│   └── PartnerConsolidationStagingDataset.json
└── pipelines/
    ├── CopyPartnerDuplicationToAzure.json
    └── PartnerConsolidationRAGPipeline.json
```

### Documentation
| Doc | Topics |
|-----|--------|
| `docs/PARTNER_CONSOLIDATION_RAG.md` | RAG architecture, Python API, Neo4j queries |
| `docs/ADF_SETUP_PARTNER_RAG.md` | ADF setup, IR config, troubleshooting |

---

## 🎯 Execution Paths

### Path A: Local Testing (Dev)
```bash
# 1. Extract from PBIX
python tools/pbix-extract.py /path/to/PartnersDuplication.pbix

# 2. Find duplicates
python tools/partner_consolidation_runner.py find-duplicates

# 3. Review in Neo4j
python tools/partner_consolidation_runner.py ingest-graphrag

# 4. Export for SQL
python tools/partner_consolidation_runner.py export-adf-sql

# 5. Execute (manual SQL)
sqlcmd -S tpd -d tlink_prod -i output/partner_consolidation_adf_staging.sql
sqlcmd -S tpd -d tlink_prod -i sql/partner_consolidation_adf.sql
```

### Path B: ADF Pipeline (Prod)
```
1. Setup IR + Linked Services + Datasets
2. Run: CopyPartnerDuplicationToAzure (test with small batch)
3. Verify data in Azure Blob: pbi-rag-sources/partner-duplication/
4. Run: PartnerConsolidationRAGPipeline (full E2E)
5. Monitor: Data Factory → Monitor → Pipeline runs
6. Check results: SELECT * FROM PARTNER_CONSOLIDATION_MAPPING
```

### Path C: Scheduled (24/7 Automation)
```
1. Create trigger in ADF: Daily at 2:00 AM
2. Pipeline: PartnerConsolidationRAGPipeline
3. Parameters: dryRun=false (after testing)
4. Webhook: Send results to Teams/Slack
5. Audit: Run queries to validate
```

---

## 📊 Data Flow Diagram

```
On-Prem                          Azure                              Tlink_Prod
────────────────────────────────────────────────────────────────────────────────

TS_PARTNER_PROFILE_WORKPLAN_VW
        │
        │ [ADF Copy Activity]
        │ (Self-Hosted IR)
        │
        ├─→ pbi-rag-sources/partner-duplication/*.json
        │
        │   [Data Flow / Python]
        │   • Load JSON
        │   • Parse partner records
        │   • Run semantic RAG
        │   • Generate consolidation plan
        │
        ├─→ pbi-rag-sources/consolidation-plans/*.json
        │
        │   [ADF Copy Activity]
        │
        └─→ PARTNER_CONSOLIDATION_STAGING
                │
                │ [Stored Procedure]
                │ sp_ExecutePartnerConsolidation
                │
                ├─→ Merge fields to canonical partners
                ├─→ Archive duplicates (status='Archived')
                ├─→ Update PARTNER_CONSOLIDATION_MAPPING
                └─→ Log to PARTNER_CONSOLIDATION_AUDIT
```

---

## ⚙️ Configuration Reference

### Self-Hosted IR Setup
```powershell
# On Windows machine with SQL access:
# 1. Download IntegrationRuntimeSetup.exe from ADF portal
# 2. Install with admin privileges
# 3. Register using key from ADF
# 4. Test connection: ping tpd, telnet tpd 1433

# Verify in PowerShell:
Get-Service "Integration Runtime Service" | Start-Service
```

### SQL Permissions
```sql
-- On tlink_prod server:
USE tlink_prod;
GRANT SELECT ON TS_PARTNER_PROFILE_WORKPLAN_VW
  TO [DOMAIN\IR_ServiceAccount];
GRANT INSERT, UPDATE ON PARTNER_CONSOLIDATION_STAGING
  TO [DOMAIN\IR_ServiceAccount];
GRANT EXECUTE ON sp_ExecutePartnerConsolidation
  TO [DOMAIN\IR_ServiceAccount];
```

### Azure Storage
```bash
# Create container:
az storage container create \
  --name pbi-rag-sources \
  --account-name tropicalragsa

# List blobs:
az storage blob list \
  --container-name pbi-rag-sources \
  --account-name tropicalragsa
```

---

## 📈 Monitoring Commands

### Check pipeline status
```sql
-- Count by status
SELECT status, COUNT(*)
FROM PARTNER_CONSOLIDATION_MAPPING
GROUP BY status;

-- View failures
SELECT consolidation_id, duplicate_cpp_name, execution_notes
FROM PARTNER_CONSOLIDATION_MAPPING
WHERE status = 'failed'
ORDER BY created_date DESC;

-- Audit trail (last 7 days)
SELECT action, table_affected, SUM(rows_affected) as total_rows
FROM PARTNER_CONSOLIDATION_AUDIT
WHERE executed_date >= GETDATE() - 7
GROUP BY action, table_affected;
```

### Check Azure Blob
```bash
az storage blob list \
  --container-name pbi-rag-sources \
  --account-name tropicalragsa \
  --output table

# Download consolidation plan
az storage blob download \
  --container-name pbi-rag-sources \
  --name consolidation-plans/latest.json \
  --account-name tropicalragsa \
  --file consolidation_plan.json
```

---

## 🆘 Common Issues

| Issue | Solution |
|-------|----------|
| IR won't connect to tpd | Verify: `ping tpd`, `telnet tpd 1433`, firewall rules |
| Copy activity fails | Check: IR running, credentials valid, table name correct |
| Low confidence scores | Try different strategy: `--strategy fuzzy` instead of `hybrid` |
| SQL consolidation fails | Check: PARTNER_CONSOLIDATION_MAPPING.execution_notes |
| Blob not created | Verify: Storage credentials in Key Vault, container exists |

---

## 🔄 Example: Running Once

```bash
# 1. Copy data
adf-run-pipeline \
  --factory tropical-dev \
  --pipeline CopyPartnerDuplicationToAzure \
  --debug

# Wait for completion...

# 2. Check Azure Blob
az storage blob list --container-name pbi-rag-sources

# 3. If data is there, run full RAG pipeline
adf-run-pipeline \
  --factory tropical-dev \
  --pipeline PartnerConsolidationRAGPipeline \
  --parameters dryRun=true

# 4. Dry run completed? Check PARTNER_CONSOLIDATION_MAPPING
# 5. Ready? Run again with dryRun=false
```

---

## 📞 Support

- **RAG Python Issues:** See `docs/PARTNER_CONSOLIDATION_RAG.md`
- **ADF Setup Issues:** See `docs/ADF_SETUP_PARTNER_RAG.md`
- **SQL Errors:** Check `PARTNER_CONSOLIDATION_MAPPING.execution_notes`
- **Neo4j Queries:** See `lib/partner_consolidation_neo4j.py` (PARTNER_CONSOLIDATION_QUERIES)

---

## 🎓 Learning Resources

1. **Understand the data flow:** `docs/ADF_SETUP_PARTNER_RAG.md` (Architecture section)
2. **Understand semantic matching:** `docs/PARTNER_CONSOLIDATION_RAG.md` (Matching Strategies)
3. **Understand SQL execution:** `sql/partner_consolidation_adf.sql` (commented steps)
4. **Understand Neo4j tracking:** `lib/partner_consolidation_neo4j.py` (schema + queries)

---

**TL;DR:**
1. Download ADF JSONs from `adf/` folder
2. Import into Data Factory
3. Configure Linked Services (SQL + Blob Storage)
4. Create Self-Hosted IR for on-prem access
5. Run test pipeline → Check Azure Blob → Review consolidations → Execute

**Status:** ✅ Ready for deployment
