"""
Partner Consolidation GraphRAG - Neo4j Integration

Stores partner similarity graphs and consolidation mappings in Neo4j for:
1. Real-time duplicate detection
2. Historical consolidation tracking
3. Cypher-based similarity queries
"""

import json
import logging
from typing import List, Dict, Optional
from datetime import datetime

try:
    from neo4j import GraphDatabase, Session
    HAS_NEO4J = True
except ImportError:
    HAS_NEO4J = False

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class PartnerConsolidationGraphRAG:
    """Neo4j-backed Partner Consolidation RAG"""

    def __init__(self, uri: str = "bolt://localhost:7687", user: str = "neo4j", password: str = "pbi2025secure"):
        self.uri = uri
        self.user = user
        self.password = password
        self.driver = None
        self.session = None

        if HAS_NEO4J:
            try:
                self.driver = GraphDatabase.driver(uri, auth=(user, password))
                self.session = self.driver.session()
                logger.info(f"✅ Connected to Neo4j at {uri}")
            except Exception as e:
                logger.error(f"❌ Failed to connect to Neo4j: {e}")

    def initialize_schema(self) -> None:
        """Create graph schema for partner consolidation"""
        if not self.driver:
            logger.error("Neo4j not connected")
            return

        cypher_queries = [
            """
            CREATE CONSTRAINT IF NOT EXISTS FOR (p:Partner) REQUIRE p.cpp_id IS UNIQUE
            """,
            """
            CREATE CONSTRAINT IF NOT EXISTS FOR (c:Consolidation) REQUIRE c.id IS UNIQUE
            """,
            """
            CREATE INDEX IF NOT EXISTS FOR (p:Partner) ON (p.cpp_name)
            """,
            """
            CREATE INDEX IF NOT EXISTS FOR (p:Partner) ON (p.status)
            """,
        ]

        with self.driver.session() as session:
            for query in cypher_queries:
                try:
                    session.run(query)
                    logger.info(f"✅ Schema created: {query[:50]}...")
                except Exception as e:
                    logger.warning(f"⚠️ Schema warning: {e}")

    def ingest_partners(self, partners_data: List[Dict]) -> None:
        """Ingest partner records into Neo4j"""
        if not self.driver:
            logger.error("Neo4j not connected")
            return

        logger.info(f"Ingesting {len(partners_data)} partners into Neo4j...")

        with self.driver.session() as session:
            for partner in partners_data:
                query = """
                MERGE (p:Partner {cpp_id: $cpp_id})
                ON CREATE SET
                    p.cpp_name = $cpp_name,
                    p.aka = $aka,
                    p.tax_id = $tax_id,
                    p.email = $email,
                    p.web_address = $web_address,
                    p.trace_id = $trace_id,
                    p.status = $status,
                    p.business_type = $business_type,
                    p.create_date = $create_date,
                    p.ingested_at = datetime()
                """
                try:
                    session.run(query, {
                        "cpp_id": partner.get("cpp_id") or partner.get("CPP_ID"),
                        "cpp_name": partner.get("cpp_name") or partner.get("CPP_NAME"),
                        "aka": partner.get("aka") or partner.get("AKA"),
                        "tax_id": partner.get("tax_id") or partner.get("TAX_ID"),
                        "email": partner.get("email") or partner.get("EMAIL_ADDRESS"),
                        "web_address": partner.get("web_address") or partner.get("WEB_ADDRESS"),
                        "trace_id": partner.get("trace_id") or partner.get("TRACE_ID"),
                        "status": partner.get("status") or partner.get("STATUS"),
                        "business_type": partner.get("business_type") or partner.get("BUSINESS_TYPE"),
                        "create_date": partner.get("create_date") or partner.get("CREATE_DATE"),
                    })
                except Exception as e:
                    logger.error(f"Error ingesting partner {partner.get('CPP_NAME')}: {e}")

    def create_similarity_edges(self, consolidation_plan: Dict) -> None:
        """Create SIMILAR_TO edges between duplicate partners in Neo4j"""
        if not self.driver:
            logger.error("Neo4j not connected")
            return

        with self.driver.session() as session:
            for consolidation in consolidation_plan.get("auto_consolidations", []):
                query = """
                MATCH (dup:Partner {cpp_id: $dup_id})
                MATCH (can:Partner {cpp_id: $can_id})
                MERGE (dup)-[rel:SIMILAR_TO {
                    confidence: $confidence,
                    similarity_score: $similarity,
                    reasoning: $reasoning,
                    created_at: datetime()
                }]->(can)
                SET rel.match_type = $match_type
                """
                try:
                    session.run(query, {
                        "dup_id": consolidation["duplicate_id"],
                        "can_id": consolidation["canonical_id"],
                        "confidence": consolidation["confidence"],
                        "similarity": consolidation["similarity"],
                        "reasoning": consolidation["reasoning"],
                        "match_type": "auto_consolidation"
                    })
                except Exception as e:
                    logger.error(f"Error creating similarity edge: {e}")

    def mark_for_consolidation(self, duplicate_id: int, canonical_id: int, confidence: float, status: str = "pending") -> None:
        """Mark a partner pair for consolidation"""
        if not self.driver:
            logger.error("Neo4j not connected")
            return

        with self.driver.session() as session:
            query = """
            MATCH (dup:Partner {cpp_id: $dup_id})
            MATCH (can:Partner {cpp_id: $can_id})
            MERGE (c:Consolidation {
                id: $dup_id + '_' + $can_id
            })
            SET c.duplicate_id = $dup_id,
                c.canonical_id = $can_id,
                c.confidence = $confidence,
                c.status = $status,
                c.created_at = datetime(),
                c.reviewed_by = null
            WITH c, dup, can
            CREATE (c)-[:CONSOLIDATES]->(dup)
            CREATE (c)-[:INTO]->(can)
            """
            try:
                session.run(query, {
                    "dup_id": duplicate_id,
                    "can_id": canonical_id,
                    "confidence": confidence,
                    "status": status
                })
                logger.info(f"✅ Marked {duplicate_id} → {canonical_id} for consolidation")
            except Exception as e:
                logger.error(f"Error marking consolidation: {e}")

    def query_similar_partners(self, partner_name: str, min_similarity: float = 0.75) -> List[Dict]:
        """Find similar partners via Cypher"""
        if not self.driver:
            logger.error("Neo4j not connected")
            return []

        with self.driver.session() as session:
            query = """
            MATCH (p:Partner)-[sim:SIMILAR_TO]->(matched:Partner)
            WHERE p.cpp_name CONTAINS $name
              AND sim.similarity_score >= $min_sim
            RETURN p.cpp_id as duplicate_id, p.cpp_name as duplicate_name,
                   matched.cpp_id as canonical_id, matched.cpp_name as canonical_name,
                   sim.confidence as confidence,
                   sim.similarity_score as similarity,
                   sim.reasoning as reasoning
            ORDER BY sim.confidence DESC
            """
            try:
                results = session.run(query, {
                    "name": partner_name,
                    "min_sim": min_similarity
                })
                return [dict(record) for record in results]
            except Exception as e:
                logger.error(f"Error querying similar partners: {e}")
                return []

    def get_pending_consolidations(self) -> List[Dict]:
        """Get all pending consolidations awaiting review"""
        if not self.driver:
            logger.error("Neo4j not connected")
            return []

        with self.driver.session() as session:
            query = """
            MATCH (c:Consolidation {status: "pending"})-[:CONSOLIDATES]->(dup:Partner)
            MATCH (c)-[:INTO]->(can:Partner)
            RETURN c.id as consolidation_id,
                   dup.cpp_id as duplicate_id, dup.cpp_name as duplicate_name,
                   can.cpp_id as canonical_id, can.cpp_name as canonical_name,
                   c.confidence as confidence,
                   c.created_at as created_at
            ORDER BY c.confidence DESC
            """
            try:
                results = session.run(query)
                return [dict(record) for record in results]
            except Exception as e:
                logger.error(f"Error fetching pending consolidations: {e}")
                return []

    def approve_consolidation(self, consolidation_id: str, approved_by: str = "system") -> None:
        """Approve a consolidation and mark for execution"""
        if not self.driver:
            logger.error("Neo4j not connected")
            return

        with self.driver.session() as session:
            query = """
            MATCH (c:Consolidation {id: $id})
            SET c.status = "approved",
                c.approved_at = datetime(),
                c.approved_by = $approved_by
            """
            try:
                session.run(query, {
                    "id": consolidation_id,
                    "approved_by": approved_by
                })
                logger.info(f"✅ Approved consolidation {consolidation_id}")
            except Exception as e:
                logger.error(f"Error approving consolidation: {e}")

    def close(self) -> None:
        """Close Neo4j connection"""
        if self.driver:
            self.driver.close()
            logger.info("Neo4j connection closed")


# Cypher Query Patterns for Partner Consolidation

PARTNER_CONSOLIDATION_QUERIES = {
    "find_duplicates_by_name": """
        MATCH (p1:Partner), (p2:Partner)
        WHERE p1.cpp_id < p2.cpp_id
          AND (p1.cpp_name = p2.cpp_name OR p1.aka = p2.cpp_name)
        RETURN p1, p2, 'exact_name_match' as match_type
        LIMIT 100
    """,

    "find_tax_id_duplicates": """
        MATCH (p1:Partner), (p2:Partner)
        WHERE p1.cpp_id < p2.cpp_id
          AND p1.tax_id IS NOT NULL
          AND p1.tax_id = p2.tax_id
        RETURN p1.cpp_id as dup_id, p1.cpp_name as dup_name,
               p2.cpp_id as can_id, p2.cpp_name as can_name,
               'tax_id_match' as match_type
    """,

    "list_consolidation_impact": """
        MATCH (c:Consolidation {status: "approved"})-[:CONSOLIDATES]->(dup:Partner)
        MATCH (c)-[:INTO]->(can:Partner)
        RETURN can.cpp_id as canonical_id, can.cpp_name as canonical_name,
               collect(dup.cpp_id) as duplicate_ids,
               count(dup) as duplicate_count
        ORDER BY duplicate_count DESC
    """,

    "audit_consolidation_history": """
        MATCH (c:Consolidation {status: "completed"})-[:CONSOLIDATES]->(dup:Partner)
        MATCH (c)-[:INTO]->(can:Partner)
        RETURN c.id, c.approved_by, c.approved_at, c.completed_at,
               dup.cpp_id as merged_from, can.cpp_id as merged_into
        ORDER BY c.completed_at DESC
        LIMIT 50
    """
}
