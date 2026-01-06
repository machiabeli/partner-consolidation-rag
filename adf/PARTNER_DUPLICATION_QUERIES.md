# Partner Duplication Queries - ADF Ready

**SQL queries extracted from PartnersDuplication.pbix**

All queries source: `TS_PARTNER_PROFILE_WORKPLAN_VW` on `tpd.tlink_prod`

---

## Query 1: Main Duplication Detection (ExistingDups)

**Purpose:** Find existing duplicate partner names grouped by status

**Used In:** Existing Duplications report page

```sql
SELECT cpp_name, status, COUNT(*) as duplicate_count
FROM TS_PARTNER_PROFILE_WORKPLAN_VW with (nolock)
WHERE status != 'Inactive'
  AND CREATE_DATE > '2019-01-01'
  AND COMPANY_ID = 1
GROUP BY cpp_name, status
HAVING COUNT(*) > 1
ORDER BY duplicate_count DESC
```

**Output Columns:**
- `cpp_name` (string) - Partner name
- `status` (string) - Partner status
- `duplicate_count` (int) - Number of duplicates

**Performance:**
- Rows: ~200-500 duplicates
- Execution: <2 seconds (view query)
- Best time: Off-peak (uses `nolock` hint)

**ADF Mapping:**
```
Source: TS_PARTNER_PROFILE_WORKPLAN_VW
Sink: JSON in pbi-rag-sources/partner-duplication/
```

---

## Query 2: Duplicate Count Over Time

**Purpose:** Track duplicate partners created over time by user/location

**Used In:** "Duplicates over time" report page

```sql
SELECT *
FROM TS_PARTNER_PROFILE_WORKPLAN_VW with (nolock)
WHERE company_id = 1
  AND (status = 'Active' OR status = 'New')
  AND create_date < GETDATE() - 0
```

**Processing in Power BI:**
```
Grouped by: CPP_NAME, CREATED_USER
Aggregated:
  - Count of records
  - Min create_date (first occurrence)
Filtered: COUNT(*) > 1
Split: USER_NAME field by "-" delimiter
  - USER_NAME.1 = User ID
  - USER_NAME.2 = Location
```

**Expanded Columns (after grouping):**
- `CPP_NAME` (string) - Partner name
- `CREATED_USER` (int) - User ID who created
- `Count of Data.CPP_NAME` (int) - How many records
- `Min of Data.CREATE_DATE` (datetime) - First created
- `Data - Copy.CREATE_DATE` (datetime) - Each occurrence date
- `Data - Copy.USER_NAME.1` (string) - User
- `Data - Copy.USER_NAME.2` (string) - Location
- `First creation?` (string) - Yes/No if this is the first occurrence

**ADF Query (extract duplicates with timeline):**
```sql
SELECT
  CPP_NAME,
  CREATED_USER,
  COUNT(*) as duplicate_count,
  MIN(CREATE_DATE) as first_created_date,
  MAX(CREATE_DATE) as last_created_date,
  COUNT(DISTINCT DATE(CREATE_DATE)) as days_span
FROM TS_PARTNER_PROFILE_WORKPLAN_VW
WHERE company_id = 1
  AND (status = 'Active' OR status = 'New')
GROUP BY CPP_NAME, CREATED_USER
HAVING COUNT(*) > 1
ORDER BY duplicate_count DESC, first_created_date ASC
```

---

## Query 3: Recent New/Proposed Partners (Query1)

**Purpose:** Get all recently created partners (last 2 days) for review

**Used In:** "New or Proposed Partners" report page

```sql
SELECT
  [CPP_ID],
  [CPP_NAME],
  [AKA],
  [BUSINESS_TYPE_ID],
  [STATUS_ID],
  [STATUS],
  [USER_NAME],
  [BUSINESS_TYPE],
  [EMAIL_ADDRESS],
  [WEB_ADDRESS],
  [TAX_ID],
  [MAIN_PHONE],
  [MAIN_FAX],
  [TOLL_PHONE],
  [ROL_ID],
  [CITY],
  [STATE],
  [COUNTRY],
  [TRACE_ID],
  [CREATE_DATE],
  [CREATED_USER],
  [EFFECTIVE_DATE],
  [EXPIRATION_DATE],
  [LAST_ACTIVITY],
  [INDUSTRY_CLASS],
  [ADDRESS_ID],
  [SED_IND],
  [SED_RECEIVE_DATE],
  [SED_EXPIRE_DATE],
  [OVERRIDE_DUPE_DETECTION_FLAG],
  [OVERRIDE_DUPE_DETECTION_USER],
  [OVERRIDE_DUPE_DETECTION_TIME],
  [COMPANY_ID]
FROM [TLINK_PROD].[dbo].[TS_PARTNER_PROFILE_WORKPLAN_VW]
WHERE CREATE_DATE > GETDATE() - 2
```

**Processing in Power BI:**
- Split USER_NAME field: "[user_id]-[location]"
  - USER_NAME.1 = user_id
  - USER_NAME.2 = location
- Display in table with: CPP_ID, CPP_NAME, STATUS, COUNTRY, CREATE_DATE, etc.

**ADF Optimized Query (for RAG):**
```sql
SELECT TOP 50000
  CPP_ID,
  CPP_NAME,
  AKA,
  BUSINESS_TYPE,
  STATUS,
  EMAIL_ADDRESS,
  WEB_ADDRESS,
  TAX_ID,
  MAIN_PHONE,
  CITY,
  STATE,
  COUNTRY,
  TRACE_ID,
  CREATE_DATE,
  INDUSTRY_CLASS,
  COMPANY_ID,
  OVERRIDE_DUPE_DETECTION_FLAG
FROM [TLINK_PROD].[dbo].[TS_PARTNER_PROFILE_WORKPLAN_VW]
WHERE CREATE_DATE > GETDATE() - 2
  AND STATUS IN ('New', 'Proposed', 'Active')
ORDER BY CREATE_DATE DESC
```

---

## Query 4: All Active Partners (AllActiveNew)

**Purpose:** Get all active/new partners for consolidation analysis

**Used In:** "Existing Duplications" report page

```sql
SELECT *
FROM TS_PARTNER_PROFILE_WORKPLAN_VW
WHERE status = 'Active'
   OR status = 'New'
   OR status = 'Proposed'
```

**Display in Power BI:**
- Filtered by COMPANY_ID (slicer)
- Filtered by STATUS (slicer)
- Columns: CPP_ID, CPP_NAME, STATUS, CREATE_DATE, EMAIL_ADDRESS, etc.

**ADF Optimized Query (for RAG):**
```sql
SELECT
  CPP_ID,
  CPP_NAME,
  AKA,
  TAX_ID,
  EMAIL_ADDRESS,
  WEB_ADDRESS,
  TRACE_ID,
  BUSINESS_TYPE,
  STATUS,
  CREATE_DATE,
  LAST_ACTIVITY,
  COMPANY_ID
FROM TS_PARTNER_PROFILE_WORKPLAN_VW
WHERE status IN ('Active', 'New', 'Proposed')
  AND COMPANY_ID IN (1, 2)
ORDER BY CPP_NAME, CREATE_DATE
```

**Performance:**
- Full table: ~350K-400K records
- Active/New only: ~50K-100K records
- Recommended: Use filter in ADF copy activity

---

## Query 5: User/Location List (UserList)

**Purpose:** Lookup table for USER_NAME split (user details)

```sql
SELECT
  [user_id],
  [login],
  [first_name],
  UPPER(LAST_NAME) + ', ' + UPPER(FIRST_NAME) as UserName,
  [initial],
  [last_name],
  [description],
  [point_id],
  [point_name],
  [location_id],
  [location_name],
  [created_by],
  [created_date],
  [updated_by],
  [updated_date],
  [last_access_date],
  [email],
  [LOG_PERFORMANCE_INFO],
  [COMPANY_ID],
  GETDATE() as ReportDate
FROM [TLINK_PROD].[dbo].[TS_SECURITY_USER_TBL] with (nolock)
WHERE login NOT LIKE '%unused%'
```

**Used For:** Enriching USER_NAME with location and user details

---

## ADF Copy Activity Configuration

### Copy Settings (Recommended)

```json
{
  "typeProperties": {
    "source": {
      "type": "SqlServerSource",
      "sqlReaderQuery": "SELECT [CPP_ID], [CPP_NAME], [AKA], [TAX_ID], [EMAIL_ADDRESS], [WEB_ADDRESS], [STATUS], [BUSINESS_TYPE], [CREATE_DATE], [TRACE_ID], [COMPANY_ID] FROM [TLINK_PROD].[dbo].[TS_PARTNER_PROFILE_WORKPLAN_VW] WHERE COMPANY_ID IN (1, 2) AND STATUS IN ('Active', 'New', 'Proposed')",
      "partitionOption": "None",
      "queryTimeout": "02:00:00"
    },
    "sink": {
      "type": "JsonSink",
      "storeSettings": {
        "type": "AzureBlobStorageWriteSettings"
      }
    },
    "enableStaging": false,
    "enableSkipIncompatibleRow": true,
    "translator": {
      "type": "TabularTranslator",
      "schemaMapping": {
        "CPP_ID": "cpp_id",
        "CPP_NAME": "cpp_name",
        "AKA": "aka",
        "TAX_ID": "tax_id",
        "EMAIL_ADDRESS": "email",
        "WEB_ADDRESS": "web_address",
        "STATUS": "status",
        "BUSINESS_TYPE": "business_type",
        "CREATE_DATE": "create_date",
        "TRACE_ID": "trace_id",
        "COMPANY_ID": "company_id"
      }
    }
  }
}
```

### Performance Tuning

| Setting | Value | Reason |
|---------|-------|--------|
| Query Timeout | 2 hours | Large dataset (50K-100K rows) |
| Partition Option | None | No parallel read needed |
| Enable Skip Incompatible Row | True | Skip NULL values gracefully |
| Batch Size | 10000 | Optimal for network transfer |
| Staging | Disabled | Direct write to Blob (faster) |

---

## SQL Query Parameters for ADF

### Parameterized Queries

For scheduled runs with date filters:

```sql
-- Parameter: @CompanyId (default: 1,2)
-- Parameter: @DaysBack (default: 2)

SELECT [CPP_ID], [CPP_NAME], [AKA], [TAX_ID], [EMAIL_ADDRESS],
       [WEB_ADDRESS], [STATUS], [BUSINESS_TYPE], [CREATE_DATE],
       [TRACE_ID], [COMPANY_ID]
FROM [TLINK_PROD].[dbo].[TS_PARTNER_PROFILE_WORKPLAN_VW]
WHERE COMPANY_ID IN (@CompanyId)
  AND STATUS IN ('Active', 'New', 'Proposed')
  AND CREATE_DATE > GETDATE() - @DaysBack
ORDER BY CREATE_DATE DESC
```

### ADF Dynamic Content

```json
{
  "parameters": {
    "companyId": "1,2",
    "daysBack": 2
  },
  "sqlReaderQuery": "SELECT * FROM TS_PARTNER_PROFILE_WORKPLAN_VW WHERE COMPANY_ID IN (@{pipeline().parameters.companyId}) AND CREATE_DATE > GETDATE() - @{pipeline().parameters.daysBack}"
}
```

---

## Testing the Copy Activity

### Step 1: Small Batch Test
```sql
-- Run this first to verify data exists
SELECT COUNT(*) as row_count
FROM TS_PARTNER_PROFILE_WORKPLAN_VW
WHERE COMPANY_ID = 1
  AND STATUS IN ('Active', 'New');
```

### Step 2: Run ADF Copy (Debug)
```
Data Factory → Pipeline → CopyPartnerDuplicationToAzure → Debug
```

### Step 3: Verify Output
```bash
# Check blob was created
az storage blob list --container-name pbi-rag-sources --account-name tropicalragsa

# Download and inspect
az storage blob download \
  --container-name pbi-rag-sources \
  --name partner-duplication/PartnerDuplication_*.json \
  --account-name tropicalragsa \
  --file sample.json

# View first 50 records
head -50 sample.json | jq '.'
```

---

## Next: Feed to RAG

Once data is in Azure Blob:

```python
from azure.storage.blob import BlobClient
import json
from lib.partner_consolidation_rag import PartnerConsolidationRAG

# Read from Blob
blob = BlobClient.from_connection_string(
  connection_string,
  container_name="pbi-rag-sources",
  blob_name="partner-duplication/PartnerDuplication_*.json"
)

data = json.loads(blob.download_blob().readall())

# Run RAG
rag = PartnerConsolidationRAG()
rag.load_partners_from_dict(data)
matches = rag.find_duplicates()

# Save results
plan = rag.get_auto_consolidation_plan()
output_blob = BlobClient.from_connection_string(
  connection_string,
  container_name="pbi-rag-sources",
  blob_name=f"consolidation-plans/plan_{timestamp}.json"
)
output_blob.upload_blob(json.dumps(plan))
```

---

**Summary:**
- **Query 1:** Existing duplicates (already known)
- **Query 2:** Duplicates over time (trend analysis)
- **Query 3:** Recent new partners (early detection)
- **Query 4:** All active partners (full dataset for RAG)
- **Query 5:** User lookup (context enrichment)

All feed into RAG for semantic similarity matching → Auto-consolidation
