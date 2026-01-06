"""
Partner Consolidation RAG - Semantic Similarity Matching

Automatically identifies and consolidates duplicate partners using:
1. Embedding-based semantic similarity (MiniLM or local GLM)
2. Fuzzy matching on name variants (AKA, TRACE_ID)
3. Business logic (tax ID, domain matching)
4. Confidence scoring for auto-assignment
"""

import json
import numpy as np
from typing import List, Dict, Tuple
from dataclasses import dataclass
from enum import Enum
import logging

try:
    from sentence_transformers import SentenceTransformer
    HAS_SENTENCE_TRANSFORMERS = True
except ImportError:
    HAS_SENTENCE_TRANSFORMERS = False

try:
    from fuzzywuzzy import fuzz
    HAS_FUZZYWUZZY = True
except ImportError:
    HAS_FUZZYWUZZY = False

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class ConsolidationStrategy(Enum):
    """Strategy for consolidating duplicate partners"""
    SEMANTIC = "semantic"  # Embedding-based similarity
    FUZZY = "fuzzy"  # String similarity
    EXACT = "exact"  # Exact field matches
    HYBRID = "hybrid"  # Combined scoring


@dataclass
class Partner:
    """Partner record with consolidation metadata"""
    cpp_id: int
    cpp_name: str
    aka: str = None
    tax_id: str = None
    email: str = None
    web_address: str = None
    trace_id: str = None
    status: str = "Active"
    business_type: str = None
    create_date: str = None
    is_canonical: bool = False

    def search_text(self) -> str:
        """Combined text for semantic search"""
        parts = [self.cpp_name]
        if self.aka:
            parts.append(self.aka)
        if self.tax_id:
            parts.append(self.tax_id)
        if self.email:
            parts.append(self.email.split('@')[0])  # Domain-less email
        return " | ".join(filter(None, parts))


@dataclass
class ConsolidationMatch:
    """Result of consolidation matching"""
    duplicate_partner: Partner
    canonical_partner: Partner
    similarity_score: float  # 0-1
    match_type: str  # "semantic", "fuzzy", "exact"
    confidence: float  # 0-1 (auto-consolidate threshold)
    reasoning: List[str]  # Why they matched

    def should_auto_consolidate(self, threshold: float = 0.85) -> bool:
        """Determine if match is confident enough for auto-consolidation"""
        return self.confidence >= threshold


class PartnerConsolidationRAG:
    """Semantic RAG for partner deduplication and consolidation"""

    def __init__(self, strategy: ConsolidationStrategy = ConsolidationStrategy.HYBRID):
        self.strategy = strategy
        self.partners: List[Partner] = []
        self.embeddings: Dict[int, np.ndarray] = {}
        self.model = None
        self.matches: List[ConsolidationMatch] = []

        # Load embedding model if available
        if HAS_SENTENCE_TRANSFORMERS and strategy in [ConsolidationStrategy.SEMANTIC, ConsolidationStrategy.HYBRID]:
            try:
                logger.info("Loading SentenceTransformer (MiniLM) for semantic matching...")
                self.model = SentenceTransformer('all-MiniLM-L6-v2')
            except Exception as e:
                logger.warning(f"Could not load SentenceTransformer: {e}")

    def load_partners_from_dict(self, partner_dicts: List[Dict]) -> None:
        """Load partners from extracted data"""
        self.partners = []
        for data in partner_dicts:
            partner = Partner(
                cpp_id=data.get('CPP_ID'),
                cpp_name=data.get('CPP_NAME'),
                aka=data.get('AKA'),
                tax_id=data.get('TAX_ID'),
                email=data.get('EMAIL_ADDRESS'),
                web_address=data.get('WEB_ADDRESS'),
                trace_id=data.get('TRACE_ID'),
                status=data.get('STATUS', 'Active'),
                business_type=data.get('BUSINESS_TYPE'),
                create_date=data.get('CREATE_DATE')
            )
            self.partners.append(partner)

        # Create embeddings if using semantic matching
        if self.model and self.strategy in [ConsolidationStrategy.SEMANTIC, ConsolidationStrategy.HYBRID]:
            self._create_embeddings()

    def _create_embeddings(self) -> None:
        """Generate embeddings for semantic matching"""
        logger.info(f"Creating embeddings for {len(self.partners)} partners...")
        texts = [p.search_text() for p in self.partners]
        embeddings = self.model.encode(texts, show_progress_bar=True)
        self.embeddings = {p.cpp_id: emb for p, emb in zip(self.partners, embeddings)}

    def _semantic_similarity(self, partner_a: Partner, partner_b: Partner) -> float:
        """Calculate semantic similarity using embeddings"""
        if not self.model or partner_a.cpp_id not in self.embeddings or partner_b.cpp_id not in self.embeddings:
            return 0.0

        emb_a = self.embeddings[partner_a.cpp_id]
        emb_b = self.embeddings[partner_b.cpp_id]

        # Cosine similarity
        similarity = np.dot(emb_a, emb_b) / (np.linalg.norm(emb_a) * np.linalg.norm(emb_b))
        return float(max(0, similarity))  # Ensure 0-1 range

    def _fuzzy_similarity(self, partner_a: Partner, partner_b: Partner) -> float:
        """Calculate fuzzy string similarity"""
        if not HAS_FUZZYWUZZY:
            return 0.0

        # Match on primary name
        name_sim = fuzz.token_sort_ratio(partner_a.cpp_name, partner_b.cpp_name) / 100.0

        # Match on AKA if available
        aka_sim = 0.0
        if partner_a.aka and partner_b.cpp_name:
            aka_sim = fuzz.token_sort_ratio(partner_a.aka, partner_b.cpp_name) / 100.0

        return max(name_sim, aka_sim)

    def _exact_matches(self, partner_a: Partner, partner_b: Partner) -> Tuple[bool, List[str]]:
        """Check for exact field matches"""
        matches = []

        if partner_a.tax_id and partner_b.tax_id and partner_a.tax_id == partner_b.tax_id:
            matches.append("tax_id_exact")

        if partner_a.email and partner_b.email and partner_a.email == partner_b.email:
            matches.append("email_exact")

        if partner_a.trace_id and partner_b.trace_id and partner_a.trace_id == partner_b.trace_id:
            matches.append("trace_id_exact")

        return len(matches) > 0, matches

    def _calculate_confidence(self, similarity: float, match_types: List[str], exact_matches: List[str]) -> float:
        """Calculate confidence score for auto-consolidation"""
        confidence = similarity

        # Boost for exact field matches
        if exact_matches:
            confidence = min(1.0, confidence + 0.15)

        # Require high semantic/fuzzy score as baseline
        if similarity < 0.60:
            confidence = 0.0

        return confidence

    def find_duplicates(self, min_similarity: float = 0.75) -> List[ConsolidationMatch]:
        """Find potential duplicate partners"""
        logger.info(f"Finding duplicates among {len(self.partners)} partners...")
        self.matches = []

        for i, partner_a in enumerate(self.partners):
            for partner_b in self.partners[i+1:]:
                # Skip self-comparison
                if partner_a.cpp_id == partner_b.cpp_id:
                    continue

                # Calculate similarity scores
                semantic_sim = 0.0
                if self.strategy in [ConsolidationStrategy.SEMANTIC, ConsolidationStrategy.HYBRID]:
                    semantic_sim = self._semantic_similarity(partner_a, partner_b)

                fuzzy_sim = 0.0
                if self.strategy in [ConsolidationStrategy.FUZZY, ConsolidationStrategy.HYBRID]:
                    fuzzy_sim = self._fuzzy_similarity(partner_a, partner_b)

                exact_match, exact_types = self._exact_matches(partner_a, partner_b)

                # Choose primary similarity based on strategy
                if self.strategy == ConsolidationStrategy.SEMANTIC:
                    primary_sim = semantic_sim
                    match_type = "semantic"
                elif self.strategy == ConsolidationStrategy.FUZZY:
                    primary_sim = fuzzy_sim
                    match_type = "fuzzy"
                elif self.strategy == ConsolidationStrategy.EXACT:
                    primary_sim = 1.0 if exact_match else 0.0
                    match_type = "exact" if exact_match else "none"
                else:  # HYBRID
                    # Weight semantic 60%, fuzzy 40%
                    primary_sim = (semantic_sim * 0.6) + (fuzzy_sim * 0.4)
                    match_type = "hybrid"

                # Skip low similarity
                if primary_sim < min_similarity:
                    continue

                # Calculate confidence
                confidence = self._calculate_confidence(primary_sim, [match_type], exact_types)

                # Determine canonical (older/more complete record)
                is_a_canonical = partner_a.create_date < partner_b.create_date if partner_a.create_date else False
                canonical = partner_a if is_a_canonical else partner_b
                duplicate = partner_b if is_a_canonical else partner_a

                reasoning = [
                    f"{match_type.title()} match: {primary_sim:.2%}",
                ]
                if exact_types:
                    reasoning.append(f"Exact matches: {', '.join(exact_types)}")

                match = ConsolidationMatch(
                    duplicate_partner=duplicate,
                    canonical_partner=canonical,
                    similarity_score=primary_sim,
                    match_type=match_type,
                    confidence=confidence,
                    reasoning=reasoning
                )

                self.matches.append(match)

        # Sort by confidence (highest first)
        self.matches.sort(key=lambda m: m.confidence, reverse=True)
        logger.info(f"Found {len(self.matches)} potential duplicates")

        return self.matches

    def get_auto_consolidation_plan(self, confidence_threshold: float = 0.85) -> Dict:
        """Generate consolidation plan for high-confidence matches"""
        consolidations = []
        for match in self.matches:
            if match.should_auto_consolidate(confidence_threshold):
                consolidations.append({
                    "duplicate_id": match.duplicate_partner.cpp_id,
                    "duplicate_name": match.duplicate_partner.cpp_name,
                    "canonical_id": match.canonical_partner.cpp_id,
                    "canonical_name": match.canonical_partner.cpp_name,
                    "confidence": match.confidence,
                    "similarity": match.similarity_score,
                    "reasoning": match.reasoning,
                    "merge_fields": self._suggest_field_merge(
                        match.duplicate_partner,
                        match.canonical_partner
                    )
                })

        return {
            "total_matches": len(self.matches),
            "auto_consolidations": consolidations,
            "requires_review": [
                {
                    "duplicate_id": m.duplicate_partner.cpp_id,
                    "canonical_id": m.canonical_partner.cpp_id,
                    "confidence": m.confidence,
                    "reason": f"Below {confidence_threshold} threshold"
                }
                for m in self.matches
                if not m.should_auto_consolidate(confidence_threshold)
            ]
        }

    def _suggest_field_merge(self, duplicate: Partner, canonical: Partner) -> Dict:
        """Suggest which fields to merge from duplicate to canonical"""
        return {
            "keep_tax_id": canonical.tax_id or duplicate.tax_id,
            "keep_email": canonical.email or duplicate.email,
            "keep_web_address": canonical.web_address or duplicate.web_address,
            "keep_aka": canonical.aka or duplicate.aka,
            "archive_duplicate_id": duplicate.cpp_id,
            "note": f"Consolidated from {duplicate.cpp_name} → {canonical.cpp_name}"
        }

    def export_consolidation_mapping(self, filepath: str) -> None:
        """Export consolidation plan to JSON for ADF/SQL"""
        plan = self.get_auto_consolidation_plan()
        with open(filepath, 'w') as f:
            json.dump(plan, f, indent=2, default=str)
        logger.info(f"Consolidation plan exported to {filepath}")


# CLI Usage
if __name__ == "__main__":
    import sys
    from pathlib import Path

    # Example: Load from PartnersDuplication extraction
    extraction_path = Path("output/extracted_data/PartnersDuplication_filtered_extraction.json")

    if extraction_path.exists():
        with open(extraction_path) as f:
            data = json.load(f)

        # Extract partner records from Query1 table
        partners_data = [
            {
                k: v for k, v in row.items()
                if not k.endswith('.1') and not k.endswith('.2')
            }
            for row in data.get('schema', {}).get('columns', [])
        ]

        # Create RAG and find duplicates
        rag = PartnerConsolidationRAG(strategy=ConsolidationStrategy.HYBRID)
        rag.load_partners_from_dict(partners_data)
        matches = rag.find_duplicates(min_similarity=0.75)

        # Export consolidation plan
        rag.export_consolidation_mapping("output/partner_consolidation_plan.json")

        print(f"✅ Found {len(matches)} duplicate partners")
        print(f"📊 Consolidation plan saved to output/partner_consolidation_plan.json")
