# Partner Consolidation RAG System

**Semantic similarity-based automatic partner deduplication and consolidation**

## Overview

This system automatically identifies and consolidates duplicate partner records using:
- **Semantic Similarity** (MiniLM embeddings) - Matches partners by meaning
- **Fuzzy Matching** - Handles name variations and typos
- **Exact Matching** - Tax ID, email, domain, trace ID matches
- **Confidence Scoring** - Auto-consolidates high-confidence matches (≥85%)

## Architecture

```
PartnersDuplication.pbix (Power BI)
         ↓
Extracted Queries (SQL)
    ├── Query1: Recent partners (last 2 days)
    ├── AllActiveNew: All active partners
    └── ExistingDups: Already-known duplicates
         ↓
Partner Consolidation RAG
    ├── Semantic Embedding (MiniLM-L6-v2)
    ├── Fuzzy String Matching
    ├── Exact Field Matching (Tax ID, Email)
    └── Hybrid Scoring
         ↓
Consolidation Plan (JSON)
         ├─→ GraphRAG (Neo4j) ← For discovery & review
         └─→ ADF SQL ← For execution in Tlink_Prod
```

## Quick Start

### 1. Find Duplicates

```bash
python tools/partner_consolidation_runner.py find-duplicates \
  --extraction output/extracted_data/PartnersDuplication_filtered_extraction.json \
  --strategy hybrid \
  --min-similarity 0.75 \
  --output output/partner_consolidation_plan.json
```

**Output:**
```json
{
  "total_matches": 42,
  "auto_consolidations": [
    {
      "duplicate_id": 1002,
      "duplicate_name": "Ocean Carrier Inc.",
      "canonical_id": 1001,
      "canonical_name": "Ocean Carriers Inc.",
      "confidence": 0.92,
      "similarity": 0.89,
      "match_type": "hybrid",
      "reasoning": [
        "Hybrid match: 89%",
        "Exact matches: tax_id_exact"
      ]
    }
  ],
  "requires_review": [...]
}
```

### 2. Review in Neo4j GraphRAG

```bash
python tools/partner_consolidation_runner.py ingest-graphrag \
  --consolidation-plan output/partner_consolidation_plan.json \
  --neo4j-uri bolt://localhost:7687 \
  --neo4j-user neo4j \
  --neo4j-password pbi2025secure
```

**Query similar partners in Neo4j:**
```cypher
MATCH (p:Partner)-[sim:SIMILAR_TO]->(matched:Partner)
WHERE p.cpp_name CONTAINS 'Ocean'
  AND sim.confidence > 0.85
RETURN p.cpp_name as duplicate,
       matched.cpp_name as canonical,
       sim.confidence as confidence
ORDER BY confidence DESC;
```

### 3. Export for ADF Execution

```bash
python tools/partner_consolidation_runner.py export-adf-sql \
  --consolidation-plan output/partner_consolidation_plan.json \
  --output output/partner_consolidation_adf_staging.sql
```

### 4. Execute in SQL / ADF

```bash
# Stage consolidations
sqlcmd -S your_server -d tlink_prod -i output/partner_consolidation_adf_staging.sql

# Execute main consolidation
sqlcmd -S your_server -d tlink_prod -i sql/partner_consolidation_adf.sql
```

## Matching Strategies

### Semantic Matching
```python
strategy = ConsolidationStrategy.SEMANTIC
# Uses sentence embeddings (MiniLM-L6-v2)
# Matches: "Ocean Carriers Inc." ≈ "Ocean Carrier" (fuzzy name variations)
# Confidence: High for genuine duplicates
```

### Fuzzy Matching
```python
strategy = ConsolidationStrategy.FUZZY
# Uses token-based string similarity (FuzzyWuzzy)
# Matches: "Ocean Carriers" ≈ "Occean Cariers" (typos)
# Good for: Name variations, misspellings
```

### Exact Matching
```python
strategy = ConsolidationStrategy.EXACT
# Requires exact field matches
# Matches: Same tax ID, email, or trace ID
# Confidence: Very high (hard rule-based)
```

### Hybrid (Recommended)
```python
strategy = ConsolidationStrategy.HYBRID
# Combines all methods: semantic (60%) + fuzzy (40%)
# Requires exact matches as tiebreaker
# Example:
#   Semantic: 85% (high match) + Tax ID exact = 92% confidence
#   Fuzzy: 78% (high match) + Email exact = 88% confidence
```

## Confidence Scoring

Confidence score determines auto-consolidation eligibility:

| Score | Behavior | Notes |
|-------|----------|-------|
| 0.85+ | Auto-consolidate | No review needed |
| 0.75-0.84 | Pending review | Requires approval |
| <0.75 | Requires review | Manual investigation |

**Boosters:**
- Exact tax ID match: +15%
- Exact email match: +10%
- Exact trace ID match: +8%

## Python API

### Basic Usage

```python
from lib.partner_consolidation_rag import PartnerConsolidationRAG, ConsolidationStrategy

# Create RAG
rag = PartnerConsolidationRAG(strategy=ConsolidationStrategy.HYBRID)

# Load partners
partners = [
    {
        "cpp_id": 1001,
        "cpp_name": "Ocean Carriers Inc.",
        "tax_id": "12-3456789",
        "email": "contact@oceancarriers.com"
    },
    # ... more partners
]
rag.load_partners_from_dict(partners)

# Find duplicates
matches = rag.find_duplicates(min_similarity=0.75)

# Get consolidation plan
plan = rag.get_auto_consolidation_plan(confidence_threshold=0.85)

# Export
rag.export_consolidation_mapping("consolidation_plan.json")
```

### Advanced: Custom Matching

```python
# Subclass and override matching logic
class CustomPartnerRAG(PartnerConsolidationRAG):
    def _calculate_confidence(self, similarity, match_types, exact_matches):
        # Custom logic
        base = similarity
        if 'tax_id_exact' in exact_matches:
            base += 0.25  # Higher boost
        return min(1.0, base)

rag = CustomPartnerRAG()
```

## Neo4j GraphRAG Schema

### Nodes
```cypher
:Partner {
  cpp_id: int,
  cpp_name: string,
  aka: string,
  tax_id: string,
  email: string,
  web_address: string,
  trace_id: string,
  status: "Active|Inactive|Archived|New|Proposed",
  business_type: string,
  create_date: datetime,
  ingested_at: datetime
}

:Consolidation {
  id: "1002_1001",  // duplicate_id_canonical_id
  duplicate_id: int,
  canonical_id: int,
  confidence: float,
  status: "pending|approved|completed|failed",
  created_at: datetime,
  approved_at: datetime,
  approved_by: string,
  completed_at: datetime
}
```

### Relationships
```cypher
(Partner)-[:SIMILAR_TO {
  confidence: 0.92,
  similarity_score: 0.89,
  reasoning: [...],
  match_type: "semantic|fuzzy|exact|hybrid",
  created_at: datetime
}]->(Partner)

(Consolidation)-[:CONSOLIDATES]->(Partner)  // The duplicate
(Consolidation)-[:INTO]->(Partner)  // The canonical
```

## SQL Integration (ADF)

### 1. Create Tracking Tables
```sql
CREATE TABLE PARTNER_CONSOLIDATION_MAPPING (
  consolidation_id INT PRIMARY KEY,
  duplicate_cpp_id INT,
  canonical_cpp_id INT,
  confidence FLOAT,
  status VARCHAR(20),  -- pending, approved, completed, failed
  created_date DATETIME,
  completed_date DATETIME
);
```

### 2. Stage Consolidations
```sql
INSERT INTO PARTNER_CONSOLIDATION_STAGING
SELECT duplicate_cpp_id, duplicate_cpp_name,
       canonical_cpp_id, canonical_cpp_name,
       confidence, similarity_score, match_type, reasoning
FROM generated_consolidation_plan;
```

### 3. Execute Merges
```sql
-- Merge fields to canonical
UPDATE TS_PARTNER_PROFILE_WORKPLAN_VW
SET EMAIL_ADDRESS = COALESCE(EMAIL_ADDRESS, dup.EMAIL_ADDRESS),
    LAST_ACTIVITY = GETDATE()
WHERE CPP_ID = @canonical_id;

-- Archive duplicate
UPDATE TS_PARTNER_PROFILE_WORKPLAN_VW
SET STATUS = 'Archived',
    OVERRIDE_DUPE_DETECTION_FLAG = 'Y'
WHERE CPP_ID = @duplicate_id;
```

See: `sql/partner_consolidation_adf.sql` for full pipeline.

## Monitoring & Audit

### View Pending Consolidations
```cypher
MATCH (c:Consolidation {status: "pending"})-[:CONSOLIDATES]->(dup:Partner)
MATCH (c)-[:INTO]->(can:Partner)
RETURN dup.cpp_name, can.cpp_name, c.confidence
ORDER BY c.confidence DESC;
```

### View Consolidation History
```sql
SELECT duplicate_cpp_name, canonical_cpp_name, confidence,
       completed_date, execution_notes
FROM PARTNER_CONSOLIDATION_MAPPING
WHERE status = 'completed'
ORDER BY completed_date DESC;
```

### Audit Log
```sql
SELECT action, table_affected, rows_affected, executed_date
FROM PARTNER_CONSOLIDATION_AUDIT
WHERE executed_date >= GETDATE() - 7
ORDER BY executed_date DESC;
```

## Performance Considerations

### Embedding Generation
- **Time:** ~280 tokens/sec with MiniLM-L6-v2
- **Partners:** 10K partners ≈ 2-3 minutes for embeddings
- **Memory:** ~100MB for 10K embeddings

### Matching Complexity
- **Quadratic:** O(n²) comparisons (unavoidable for all-pairs matching)
- **10K partners:** ~100M comparisons
- **Optimization:** Use min_similarity threshold to skip low scores early

### Database Impact
- **Consolidation execution:** Locks on PARTNER tables (~5-10 seconds per 100 consolidations)
- **Best practice:** Run during maintenance window or off-peak hours
- **Rollback:** All changes tracked in PARTNER_CONSOLIDATION_AUDIT

## Troubleshooting

### No embeddings generated
```
Error: "Could not load SentenceTransformer"
```
**Solution:** Install dependencies
```bash
pip install sentence-transformers torch
```

### Low confidence scores
```
Similarity: 0.40, Confidence: 0.30
```
**Cause:** Partners too dissimilar or using wrong strategy
**Solution:** Try fuzzy matching instead, or lower min_similarity threshold

### SQL consolidation fails
```
Error: "Failed to consolidate 1002 → 1001"
```
**Check:**
1. Partner IDs exist in TS_PARTNER_PROFILE_WORKPLAN_VW
2. No foreign key constraints blocking update
3. User has UPDATE permissions on tables

See PARTNER_CONSOLIDATION_MAPPING.execution_notes for details.

## Related Queries from PartnersDuplication.pbix

### ExistingDups (Known Duplicates)
```sql
SELECT cpp_name, status, COUNT(*)
FROM TS_PARTNER_PROFILE_WORKPLAN_VW
WHERE status != 'Inactive'
  AND CREATE_DATE > '2019-01-01'
  AND COMPANY_ID = 1
GROUP BY cpp_name, status
HAVING COUNT(*) > 1
```

### Count of duplicates over time
```sql
SELECT *
FROM TS_PARTNER_PROFILE_WORKPLAN_VW
WHERE company_id = 1
  AND (status = 'Active' OR status = 'New')
GROUP BY CPP_NAME, CREATED_USER
HAVING COUNT(*) > 1
```

## Next Steps

1. **Validate:** Review top 10 consolidation candidates in Neo4j
2. **Approve:** Mark consolidations as "approved" via dashboard
3. **Execute:** Run ADF pipeline to consolidate in production
4. **Monitor:** Track audit logs for issues
5. **Iterate:** Tune confidence thresholds based on results

---

**Last Updated:** 2026-01-06
**Status:** Production-ready
**Maintained By:** Data Platform Team
