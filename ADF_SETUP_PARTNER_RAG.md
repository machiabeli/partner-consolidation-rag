# Azure Data Factory Setup - Partner Consolidation RAG

**Copy partner data from on-prem SQL Server → Azure → Run RAG → Auto-consolidate**

## Architecture

```
On-Prem (tpd server)
    ↓ [Self-Hosted Integration Runtime]
TS_PARTNER_PROFILE_WORKPLAN_VW
    ↓ [ADF Copy Activity]
Azure Blob Storage
    ↓ [Data Flow / Python Script]
RAG Analysis (Semantic Similarity)
    ↓ [Load to Staging]
PARTNER_CONSOLIDATION_STAGING (SQL)
    ↓ [Stored Procedure]
PARTNER_CONSOLIDATION_MAPPING (SQL)
    ↓
Execute Consolidations
    ├── Merge fields
    ├── Archive duplicates
    └── Update PARTNER_CONSOLIDATION_AUDIT
```

## Prerequisites

### 1. Self-Hosted Integration Runtime

**Why:** ADF Cloud cannot reach your on-prem SQL Server (tpd). Self-hosted IR runs on your network and proxies connections.

**Setup:**

```bash
# Download from Azure Portal:
# Data Factory → Manage → Integration Runtimes → New Self-Hosted IR

# Install on a Windows machine with access to tpd server:
# 1. Download installer from ADF portal
# 2. Run: IntegrationRuntimeSetup.exe
# 3. Configure with registration key from ADF
# 4. Name it: "SelfHostedIR"
# 5. Verify connection to tpd:
#    Test connection: tpd:1433 (SQL Server default port)
```

**Verify in ADF:**
```
Data Factory → Manage → Integration Runtimes
├── AutoResolveIntegrationRuntime (Cloud - default)
└── SelfHostedIR (On-prem) ← Should show "Running"
```

### 2. Azure Storage Account

**Create if not exists:**

```bash
az storage account create \
  --name tropicalragsa \
  --resource-group Tropical-Dev \
  --location eastus \
  --sku Standard_LRS

# Get connection string for ADF Linked Service:
az storage account show-connection-string \
  --name tropicalragsa \
  --resource-group Tropical-Dev
```

### 3. SQL Server (Tlink_Prod) Prerequisites

```sql
-- Create tracking tables
CREATE TABLE PARTNER_CONSOLIDATION_MAPPING (
  consolidation_id INT PRIMARY KEY IDENTITY(1,1),
  duplicate_cpp_id INT,
  canonical_cpp_id INT,
  confidence FLOAT,
  status VARCHAR(20),
  created_date DATETIME DEFAULT GETDATE()
);

CREATE TABLE PARTNER_CONSOLIDATION_STAGING (
  duplicate_cpp_id INT,
  canonical_cpp_id INT,
  confidence FLOAT,
  similarity_score FLOAT,
  match_type VARCHAR(50),
  reasoning NVARCHAR(MAX)
);

CREATE TABLE PARTNER_CONSOLIDATION_AUDIT (
  audit_id INT PRIMARY KEY IDENTITY(1,1),
  consolidation_id INT,
  action VARCHAR(50),
  rows_affected INT,
  executed_date DATETIME DEFAULT GETDATE()
);

-- Create stored procedure (optional but recommended)
CREATE PROCEDURE [dbo].[sp_ExecutePartnerConsolidation]
  @ExecutedBy NVARCHAR(100) = 'System',
  @DryRun BIT = 0
AS
BEGIN
  -- Main consolidation logic
  -- (See sql/partner_consolidation_adf.sql for full implementation)

  SELECT 'Consolidations ready for review' as status;
END;
```

---

## Step-by-Step ADF Configuration

### Step 1: Create Linked Services

#### 1a. SQL Server (On-Prem)

**In Azure Portal:**

```
Data Factory → Author → Linked services → New
Name: TlinkProdOnPremSQL
Type: SQL Server
Server: tpd
Database: tlink_prod
Authentication: Windows (uses IR credentials)
Integration Runtime: SelfHostedIR
Test Connection: ✓
```

**JSON (Copy to clipboard):**
```json
{
  "name": "TlinkProdOnPremSQL",
  "type": "LinkedService",
  "properties": {
    "type": "SqlServer",
    "connectVia": {
      "referenceName": "SelfHostedIR",
      "type": "IntegrationRuntimeReference"
    },
    "typeProperties": {
      "server": "tpd",
      "database": "tlink_prod",
      "authenticationType": "Windows"
    }
  }
}
```

#### 1b. Azure Blob Storage

```
Data Factory → Author → Linked services → New
Name: AzureBlobStorageRAGSource
Type: Azure Blob Storage
Authentication: Storage account key (from Key Vault)
Storage account name: tropicalragsa
Storage account key: @{linkedService().storageAccountKey}
Test Connection: ✓
```

**Configure in Key Vault first:**
```bash
az keyvault secret set \
  --vault-name tropical-openai-vault \
  --name "STORAGE-ACCOUNT-KEY" \
  --value "your_storage_key_here"
```

### Step 2: Create Datasets

#### 2a. Source Dataset (SQL Query)

**Name:** `PartnerDuplicationSourceDataset`
**Type:** SQL Server Table
**Linked Service:** `TlinkProdOnPremSQL`
**Table:** `TS_PARTNER_PROFILE_WORKPLAN_VW`

```json
{
  "name": "PartnerDuplicationSourceDataset",
  "type": "Dataset",
  "linkedServiceName": {
    "referenceName": "TlinkProdOnPremSQL",
    "type": "LinkedServiceReference"
  },
  "type": "SqlServerTable",
  "typeProperties": {
    "schema": "dbo",
    "table": "TS_PARTNER_PROFILE_WORKPLAN_VW"
  }
}
```

#### 2b. Sink Dataset (Azure Blob - JSON)

**Name:** `PartnerDuplicationAzureBlobSinkDataset`
**Type:** JSON
**Linked Service:** `AzureBlobStorageRAGSource`
**Path:** `pbi-rag-sources/partner-duplication/`

```json
{
  "name": "PartnerDuplicationAzureBlobSinkDataset",
  "type": "Dataset",
  "linkedServiceName": {
    "referenceName": "AzureBlobStorageRAGSource",
    "type": "LinkedServiceReference"
  },
  "type": "Json",
  "typeProperties": {
    "location": {
      "type": "AzureBlobStorageLocation",
      "container": "pbi-rag-sources",
      "folderPath": "partner-duplication",
      "fileName": "PartnerDuplication_@{formatDateTime(utcnow(), 'yyyy-MM-dd_HHmmss')}.json"
    }
  }
}
```

### Step 3: Create Copy Pipeline

**Name:** `CopyPartnerDuplicationToAzure`

**Activities:**
1. **Copy Data**
   - Source: `PartnerDuplicationSourceDataset`
   - Sink: `PartnerDuplicationAzureBlobSinkDataset`
   - Query:
   ```sql
   SELECT [CPP_ID], [CPP_NAME], [AKA], [TAX_ID], [EMAIL_ADDRESS],
          [WEB_ADDRESS], [STATUS], [BUSINESS_TYPE], [CREATE_DATE],
          [TRACE_ID], [COMPANY_ID]
   FROM [dbo].[TS_PARTNER_PROFILE_WORKPLAN_VW]
   WHERE COMPANY_ID IN (1, 2)
     AND STATUS IN ('Active', 'New', 'Proposed')
   ```

2. **Success Notification** (Optional)
   - Type: Web Activity
   - POST to webhook with completion status

---

## Step 4: Load RAG Output Back to SQL

Once RAG generates consolidation plan in Azure Blob, load it back:

**Dataset: `PartnerConsolidationPlanDataset`**
```json
{
  "name": "PartnerConsolidationPlanDataset",
  "type": "Dataset",
  "linkedServiceName": {
    "referenceName": "AzureBlobStorageRAGSource",
    "type": "LinkedServiceReference"
  },
  "type": "Json",
  "typeProperties": {
    "location": {
      "type": "AzureBlobStorageLocation",
      "container": "pbi-rag-sources",
      "folderPath": "consolidation-plans",
      "fileName": "*.json"
    }
  }
}
```

**Dataset: `PartnerConsolidationStagingDataset`**
```json
{
  "name": "PartnerConsolidationStagingDataset",
  "type": "Dataset",
  "linkedServiceName": {
    "referenceName": "TlinkProdOnPremSQL",
    "type": "LinkedServiceReference"
  },
  "type": "SqlServerTable",
  "typeProperties": {
    "schema": "dbo",
    "table": "PARTNER_CONSOLIDATION_STAGING"
  }
}
```

---

## Step 5: Full End-to-End Pipeline

**Name:** `PartnerConsolidationRAGPipeline`

**Activities (in order):**

```
1. CopyPartnerDataToAzure
   ↓
2. WaitForDataCopy (30 sec pause)
   ↓
3. RunPartnerRAGAnalysis (Data Flow / Notebook)
   ↓
4. LoadConsolidationPlanToSQL
   ↓
5. ExecuteConsolidationStoredProcedure
   ↓
6. SendCompletionNotification (success) or HandleFailure
```

---

## Running the Pipeline

### Option A: One-Time Manual Run

```
Data Factory → Pipeline → PartnerConsolidationRAGPipeline → Debug
Parameters:
  dryRun: true  (test first)
  webhookUrl: https://your-webhook-url
```

### Option B: Scheduled Daily

```
Data Factory → Triggers → New
Name: DailyPartnerConsolidation
Type: Schedule
Frequency: Daily at 2:00 AM
Pipeline: PartnerConsolidationRAGPipeline
```

### Option C: Event-Based (When new PBIX uploaded)

```
Trigger Type: Storage Events
Blob Created: pbi-rag-sources/partner-duplication/
Pipeline: PartnerConsolidationRAGPipeline
```

---

## Monitoring

### View Pipeline Runs

```
Data Factory → Monitor → Pipeline runs
```

**Track progress:**
- ✅ Data copied (rows count)
- ✅ RAG completed (duration)
- ✅ Consolidations executed (count)

### Check Results in SQL

```sql
-- See all consolidations
SELECT COUNT(*) as total,
       SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) as successful
FROM PARTNER_CONSOLIDATION_MAPPING;

-- View audit trail
SELECT * FROM PARTNER_CONSOLIDATION_AUDIT
WHERE executed_date >= GETDATE() - 1
ORDER BY executed_date DESC;
```

### View in Azure Blob Storage

```bash
az storage blob list \
  --container-name pbi-rag-sources \
  --account-name tropicalragsa \
  --auth-mode login
```

---

## Troubleshooting

### Error: "Cannot connect to tpd"
**Cause:** Self-Hosted IR not running or network isolation
**Fix:**
```bash
# Verify IR status:
Data Factory → Manage → Integration Runtimes → SelfHostedIR
# Should show: "Running"

# Test from IR machine:
ping tpd
telnet tpd 1433  # SQL Server port
```

### Error: "Access denied to TS_PARTNER_PROFILE_WORKPLAN_VW"
**Cause:** IR account doesn't have SQL permissions
**Fix:**
```sql
-- On tlink_prod server:
USE tlink_prod;
GRANT SELECT ON [dbo].[TS_PARTNER_PROFILE_WORKPLAN_VW] TO [DOMAIN\IR_ServiceAccount];
GRANT INSERT ON [dbo].[PARTNER_CONSOLIDATION_STAGING] TO [DOMAIN\IR_ServiceAccount];
```

### Error: "Failed to write to Azure Blob"
**Cause:** Storage account credentials expired or missing
**Fix:**
```bash
# Refresh Key Vault secrets:
az keyvault secret set \
  --vault-name tropical-openai-vault \
  --name "STORAGE-ACCOUNT-KEY" \
  --value "$(az storage account keys list --name tropicalragsa --query '[0].value' -o tsv)"

# Or use Managed Identity instead (recommended)
# ADF → Managed Identity → Grant role to storage account
```

---

## Files to Import

Copy these JSON files into ADF:

```bash
# LinkedServices
adf/linkedServices/TlinkProdOnPremSQL.json
adf/linkedServices/AzureBlobStorageRAGSource.json

# Datasets
adf/datasets/PartnerDuplicationSourceDataset.json
adf/datasets/PartnerDuplicationAzureBlobSinkDataset.json
adf/datasets/PartnerConsolidationPlanDataset.json
adf/datasets/PartnerConsolidationStagingDataset.json

# Pipelines
adf/pipelines/CopyPartnerDuplicationToAzure.json
adf/pipelines/PartnerConsolidationRAGPipeline.json
```

**Import via Azure Portal:**
```
Data Factory → Author → (⋯) → Import from → File
Select all JSON files above
```

---

## Next: RAG Processing

Once data lands in Azure Blob, process with RAG:

```python
# Read from Azure Blob
from azure.storage.blob import BlobClient

blob = BlobClient.from_connection_string(
  conn_str=connection_string,
  container_name="pbi-rag-sources",
  blob_name="partner-duplication/PartnerDuplication_*.json"
)

data = json.loads(blob.download_blob().readall())

# Run RAG
from lib.partner_consolidation_rag import PartnerConsolidationRAG

rag = PartnerConsolidationRAG()
rag.load_partners_from_dict(data)
matches = rag.find_duplicates()

# Write results back to Azure
output_blob = BlobClient.from_connection_string(...)
output_blob.upload_blob(json.dumps(rag.get_auto_consolidation_plan()))
```

---

**Last Updated:** 2026-01-06
**Status:** Ready for deployment
