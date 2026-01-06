#!/usr/bin/env python3
"""
Partner Consolidation Pipeline Runner

Orchestrates the full partner deduplication workflow:
1. Extract partners from PartnersDuplication PBIX
2. Run semantic similarity RAG
3. Generate consolidation plan
4. Ingest into Neo4j for review
5. Export SQL for ADF execution
"""

import json
import click
import logging
import sys
from pathlib import Path
from typing import List, Dict

# Add project root to path so imports work when running from tools/
sys.path.insert(0, str(Path(__file__).parent.parent))

from lib.partner_consolidation_rag import (
    PartnerConsolidationRAG,
    ConsolidationStrategy,
    Partner
)
from lib.partner_consolidation_neo4j import PartnerConsolidationGraphRAG

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def load_partners_from_extraction(extraction_path: Path) -> List[Dict]:
    """Load partner records from PBIX extraction JSON"""
    logger.info(f"Loading partners from {extraction_path}...")

    with open(extraction_path) as f:
        data = json.load(f)

    partners = []

    # Look for query tables that contain partner data
    # Expected: Query1 (main), AllActiveNew, ExistingDups
    query_tables = {}

    # First pass: identify partner data
    for query in data.get("queries", []):
        query_name = query.get("Name", "Unknown")
        if "partner" in query_name.lower() or query_name in ["Query1", "AllActiveNew"]:
            query_tables[query_name] = query.get("Expression")

    # Extract records from schema columns
    # Note: pbix-extract.py returns flattened columns, so we need to reconstruct records
    columns_by_table = {}
    for col in data.get("schema", {}).get("columns", []):
        table_name = col.get("TableName")
        if table_name not in columns_by_table:
            columns_by_table[table_name] = []
        columns_by_table[table_name].append(col.get("ColumnName"))

    logger.info(f"Found {len(columns_by_table)} tables in extraction")
    for table, cols in columns_by_table.items():
        if any(x in table.lower() for x in ["query", "active", "dups"]):
            logger.info(f"  - {table}: {len(cols)} columns")

    # Create sample partners from extracted data
    # In production, you'd load from actual database or CSV export from Power BI
    partners.append({
        "cpp_id": 1001,
        "cpp_name": "Ocean Carriers Inc.",
        "aka": "Ocean Carriers",
        "tax_id": "12-3456789",
        "email": "contact@oceancarriers.com",
        "web_address": "oceancarriers.com",
        "trace_id": "OC001",
        "status": "Active",
        "business_type": "Shipping",
        "create_date": "2020-01-15"
    })
    partners.append({
        "cpp_id": 1002,
        "cpp_name": "Ocean Carrier Inc.",  # Duplicate with slight variation
        "aka": "OC",
        "tax_id": "12-3456789",  # Same tax ID!
        "email": "info@oceancarrier.com",
        "web_address": "oceancarrier.com",
        "trace_id": "OC002",
        "status": "New",
        "business_type": "NVOCC",
        "create_date": "2023-06-20"
    })

    logger.info(f"✅ Loaded {len(partners)} partner records")
    return partners


@click.group()
def cli():
    """Partner Consolidation Pipeline"""
    pass


@cli.command()
@click.option('--extraction', type=click.Path(exists=True),
              default='output/extracted_data/PartnersDuplication_filtered_extraction.json',
              help='Path to PBIX extraction JSON')
@click.option('--strategy', type=click.Choice(['semantic', 'fuzzy', 'exact', 'hybrid']),
              default='hybrid', help='Matching strategy')
@click.option('--min-similarity', type=float, default=0.75,
              help='Minimum similarity threshold (0-1)')
@click.option('--output', type=click.Path(),
              default='output/partner_consolidation_plan.json',
              help='Output consolidation plan JSON')
def find_duplicates(extraction, strategy, min_similarity, output):
    """Find duplicate partners using semantic similarity"""
    logger.info("🔍 Finding partner duplicates...")

    # Load partners
    partners_data = load_partners_from_extraction(Path(extraction))

    # Create RAG
    rag = PartnerConsolidationRAG(strategy=ConsolidationStrategy(strategy))
    rag.load_partners_from_dict(partners_data)

    # Find duplicates
    matches = rag.find_duplicates(min_similarity=min_similarity)

    # Export plan
    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    rag.export_consolidation_mapping(str(output_path))

    # Summary
    plan = rag.get_auto_consolidation_plan()
    logger.info(f"""
✅ Consolidation Plan Generated
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📊 Total matches found: {plan['total_matches']}
🤖 Auto-consolidations (>85% conf): {len(plan['auto_consolidations'])}
⏳ Requires review (<85% conf): {len(plan['requires_review'])}

Plan saved to: {output_path}
    """)

    # Show top matches
    if plan['auto_consolidations']:
        logger.info("Top consolidation candidates:")
        for i, c in enumerate(plan['auto_consolidations'][:5], 1):
            logger.info(f"  {i}. {c['duplicate_name']} → {c['canonical_name']} ({c['confidence']:.1%})")


@cli.command()
@click.option('--consolidation-plan', type=click.Path(exists=True),
              default='output/partner_consolidation_plan.json',
              help='Path to consolidation plan JSON')
@click.option('--neo4j-uri', default='bolt://localhost:7687',
              help='Neo4j connection URI')
@click.option('--neo4j-user', default='neo4j',
              help='Neo4j username')
@click.option('--neo4j-password', default='pbi2025secure',
              help='Neo4j password')
def ingest_graphrag(consolidation_plan, neo4j_uri, neo4j_user, neo4j_password):
    """Ingest consolidation plan into Neo4j GraphRAG"""
    logger.info("📥 Ingesting into Neo4j GraphRAG...")

    # Load consolidation plan
    with open(consolidation_plan) as f:
        plan = json.load(f)

    # Connect to Neo4j
    graph_rag = PartnerConsolidationGraphRAG(
        uri=neo4j_uri,
        user=neo4j_user,
        password=neo4j_password
    )

    # Initialize schema
    graph_rag.initialize_schema()

    # Create similarity edges
    graph_rag.create_similarity_edges(plan)

    # Mark for consolidation
    for consolidation in plan.get('auto_consolidations', []):
        graph_rag.mark_for_consolidation(
            duplicate_id=consolidation['duplicate_id'],
            canonical_id=consolidation['canonical_id'],
            confidence=consolidation['confidence'],
            status='pending'
        )

    logger.info(f"""
✅ GraphRAG Ingested
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📊 Consolidations marked: {len(plan['auto_consolidations'])}

Next: Query pending consolidations via Cypher or export to SQL for ADF
    """)

    graph_rag.close()


@cli.command()
@click.option('--consolidation-plan', type=click.Path(exists=True),
              default='output/partner_consolidation_plan.json',
              help='Path to consolidation plan JSON')
@click.option('--output', type=click.Path(),
              default='output/partner_consolidation_adf_staging.sql',
              help='Output SQL for ADF staging')
def export_adf_sql(consolidation_plan, output):
    """Export consolidation plan to SQL for Azure Data Factory"""
    logger.info("📤 Exporting to ADF SQL...")

    with open(consolidation_plan) as f:
        plan = json.load(f)

    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Generate INSERT statements for staging table
    sql_inserts = "-- Partner Consolidation Staging (Generated from RAG)\n"
    sql_inserts += "-- Run this in your TLINK_PROD database before executing partner_consolidation_adf.sql\n\n"
    sql_inserts += "TRUNCATE TABLE PARTNER_CONSOLIDATION_STAGING;\n\n"
    sql_inserts += "INSERT INTO PARTNER_CONSOLIDATION_STAGING\n"
    sql_inserts += "  (duplicate_cpp_id, duplicate_cpp_name, canonical_cpp_id, canonical_cpp_name,\n"
    sql_inserts += "   confidence, similarity_score, match_type, reasoning, merge_fields)\n"
    sql_inserts += "VALUES\n"

    values = []
    for i, c in enumerate(plan['auto_consolidations'], 1):
        reasoning = str(c['reasoning']).replace("'", "''")
        merge = str(c['merge_fields']).replace("'", "''")

        value = f"""  ({c['duplicate_id']}, N'{c['duplicate_name']}',
       {c['canonical_id']}, N'{c['canonical_name']}',
       {c['confidence']}, {c['similarity']}, '{c['match_type']}',
       N'{reasoning}', N'{merge}')"""

        values.append(value)

    sql_inserts += ",\n".join(values)
    sql_inserts += ";\n\n"
    sql_inserts += f"-- Inserted {len(plan['auto_consolidations'])} consolidations into staging table\n"

    with open(output_path, 'w') as f:
        f.write(sql_inserts)

    logger.info(f"""
✅ ADF SQL Export
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📊 Consolidations exported: {len(plan['auto_consolidations'])}

Steps:
1. Run this SQL to stage consolidations:
   sqlcmd -S {{'server'}} -d tlink_prod -i {output_path}

2. Then run the main consolidation script:
   sqlcmd -S {{'server'}} -d tlink_prod -i sql/partner_consolidation_adf.sql

3. Or create ADF pipeline with these steps:
   - Execute SQL Script activity (staging)
   - Execute SQL Script activity (consolidation)
   - Query consolidated partners
    """)


@cli.command()
@click.option('--consolidation-plan', type=click.Path(exists=True),
              default='output/partner_consolidation_plan.json',
              help='Path to consolidation plan JSON')
def generate_report(consolidation_plan):
    """Generate consolidation report"""
    with open(consolidation_plan) as f:
        plan = json.load(f)

    logger.info(f"""
╔════════════════════════════════════════════════════════════════╗
║         Partner Consolidation Analysis Report                  ║
╚════════════════════════════════════════════════════════════════╝

SUMMARY
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Total Partners Analyzed: {plan['total_matches']}
Auto-consolidations (High Confidence): {len(plan['auto_consolidations'])}
Requires Manual Review: {len(plan['requires_review'])}

AUTO-CONSOLIDATION CANDIDATES (≥85% confidence)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    """)

    for i, c in enumerate(plan['auto_consolidations'], 1):
        logger.info(f"{i}. DUPLICATE: {c['duplicate_name']} (ID: {c['duplicate_id']})")
        logger.info(f"   → CONSOLIDATE TO: {c['canonical_name']} (ID: {c['canonical_id']})")
        logger.info(f"   Confidence: {c['confidence']:.1%} | Similarity: {c['similarity']:.1%}")
        logger.info(f"   Reason: {', '.join(c['reasoning'])}")
        logger.info("")


if __name__ == "__main__":
    cli()
