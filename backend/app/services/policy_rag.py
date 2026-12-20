import math
import re
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.models import (
    PolicyChunk,
    PolicyDocument,
    PolicyProcessingStatus,
    PolicySourceType,
    PolicyVersion,
    PolicyVersionStatus,
    PolicyVisibilityScope,
    StaffProfile,
    StaffRole,
)
from app.services.policy_pipeline import (
    DeterministicHashEmbeddingProvider,
    get_embedding_provider,
    strip_injection_lines,
)


@dataclass(frozen=True)
class RetrievedChunk:
    chunk: PolicyChunk
    version: PolicyVersion
    document: PolicyDocument
    score: float


@dataclass(frozen=True)
class CitationItem:
    document_id: int
    document_code: str
    document_title: str
    version_number: int
    page_number: int
    section_title: str | None
    chunk_id: int
    excerpt: str
    source_type: PolicySourceType
    source_attribution: str | None
    license_info: str | None
    score: float


@dataclass(frozen=True)
class PolicyAnswerResult:
    status: str  # "ANSWERED" | "INSUFFICIENT_EVIDENCE"
    generation_mode: str
    answer: str
    citations: list[CitationItem]
    injection_filtered_count: int


class PolicyAnswerGenerator(Protocol):
    generation_mode: str

    def generate(self, query: str, retrieved: list[RetrievedChunk]) -> PolicyAnswerResult: ...


class DeterministicGroundedGenerator:
    """Deterministic grounded synthesizer for local/CI verification (never represented as live LLM)."""

    generation_mode = "deterministic_grounded"

    def generate(self, query: str, retrieved: list[RetrievedChunk]) -> PolicyAnswerResult:
        if not retrieved:
            return PolicyAnswerResult(
                status="INSUFFICIENT_EVIDENCE",
                generation_mode=self.generation_mode,
                answer=(
                    "Insufficient authorized policy evidence was found to answer this question. "
                    "Verify that an active policy covering this topic exists for your department and role."
                ),
                citations=[],
                injection_filtered_count=0,
            )

        query_terms = set(DeterministicHashEmbeddingProvider.tokenize(query))
        citations: list[CitationItem] = []
        answer_sentences: list[str] = []
        injection_filtered_count = 0

        for item in retrieved:
            raw_text = item.chunk.content
            if item.chunk.has_injection_signal:
                injection_filtered_count += 1
                raw_text = strip_injection_lines(raw_text)
            if not raw_text:
                continue

            sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", raw_text) if s.strip()]
            best_sentence = raw_text
            if sentences and query_terms:
                best_sentence = max(
                    sentences,
                    key=lambda s: len(
                        query_terms & set(DeterministicHashEmbeddingProvider.tokenize(s))
                    ),
                )

            excerpt = raw_text[:320].strip()
            if len(raw_text) > 320:
                excerpt += "..."

            citations.append(
                CitationItem(
                    document_id=item.document.id,
                    document_code=item.document.code,
                    document_title=item.document.title,
                    version_number=item.version.version_number,
                    page_number=item.chunk.page_number,
                    section_title=item.chunk.section_title,
                    chunk_id=item.chunk.id,
                    excerpt=excerpt,
                    source_type=item.document.source_type,
                    source_attribution=item.document.source_attribution,
                    license_info=item.document.license_info,
                    score=round(item.score, 4),
                )
            )
            if len(answer_sentences) < 2:
                answer_sentences.append(
                    f"[{item.document.code} v{item.version.version_number}, p.{item.chunk.page_number}] {best_sentence}"
                )

        if not citations:
            return PolicyAnswerResult(
                status="INSUFFICIENT_EVIDENCE",
                generation_mode=self.generation_mode,
                answer=(
                    "Retrieved policy excerpts contained unsafe instruction patterns and were excluded "
                    "to preserve policy grounding."
                ),
                citations=[],
                injection_filtered_count=injection_filtered_count,
            )

        return PolicyAnswerResult(
            status="ANSWERED",
            generation_mode=self.generation_mode,
            answer=" ".join(answer_sentences),
            citations=citations,
            injection_filtered_count=injection_filtered_count,
        )


def get_answer_generator() -> PolicyAnswerGenerator:
    return DeterministicGroundedGenerator()


def policy_visibility_filter(actor: StaffProfile):
    dept_lower = actor.department.strip().lower()
    if actor.role == StaffRole.ADMIN:
        return None
    if actor.role == StaffRole.MANAGER:
        return or_(
            PolicyDocument.visibility_scope == PolicyVisibilityScope.ALL_STAFF,
            PolicyDocument.visibility_scope == PolicyVisibilityScope.MANAGERS_ONLY,
            (
                (PolicyDocument.visibility_scope == PolicyVisibilityScope.DEPARTMENT)
                & (func.lower(PolicyDocument.department) == dept_lower)
            ),
        )
    return or_(
        PolicyDocument.visibility_scope == PolicyVisibilityScope.ALL_STAFF,
        (
            (PolicyDocument.visibility_scope == PolicyVisibilityScope.DEPARTMENT)
            & (func.lower(PolicyDocument.department) == dept_lower)
        ),
    )


def can_actor_access_policy(actor: StaffProfile, doc: PolicyDocument) -> bool:
    if actor.role == StaffRole.ADMIN:
        return True
    if doc.visibility_scope == PolicyVisibilityScope.ALL_STAFF:
        return True
    if doc.visibility_scope == PolicyVisibilityScope.MANAGERS_ONLY:
        return actor.role == StaffRole.MANAGER
    if doc.visibility_scope == PolicyVisibilityScope.DEPARTMENT:
        return bool(
            doc.department
            and doc.department.strip().casefold() == actor.department.strip().casefold()
        )
    return False


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def _blended_score(query_tokens: set[str], chunk: PolicyChunk, cosine_sim: float) -> float:
    chunk_tokens = set(DeterministicHashEmbeddingProvider.tokenize(chunk.content))
    if not query_tokens or not chunk_tokens:
        return 0.0
    overlap = query_tokens & chunk_tokens
    if not overlap:
        return 0.0
    lexical_recall = len(overlap) / len(query_tokens)
    return 0.65 * max(0.0, cosine_sim) + 0.35 * lexical_recall


def retrieve_authorized_chunks(
    db: Session,
    *,
    actor: StaffProfile,
    query: str,
    top_k: int = 4,
    min_score: float = 0.22,
) -> list[RetrievedChunk]:
    embedder = get_embedding_provider()
    query_vec = embedder.embed_texts([query])[0]
    query_tokens = set(DeterministicHashEmbeddingProvider.tokenize(query))
    if not query_tokens:
        return []

    vis_filter = policy_visibility_filter(actor)
    is_pg = db.bind is not None and db.bind.dialect.name == "postgresql"

    base_stmt = (
        select(PolicyChunk)
        .join(PolicyChunk.version)
        .join(PolicyVersion.document)
        .options(joinedload(PolicyChunk.version).joinedload(PolicyVersion.document))
        .where(
            PolicyVersion.status == PolicyVersionStatus.ACTIVE,
            PolicyVersion.processing_status == PolicyProcessingStatus.READY,
            PolicyChunk.embedding.is_not(None),
        )
    )
    if vis_filter is not None:
        base_stmt = base_stmt.where(vis_filter)

    if is_pg:
        distance_expr = PolicyChunk.embedding.cosine_distance(query_vec)
        rows = db.execute(
            base_stmt.add_columns((1.0 - distance_expr).label("cosine_sim"))
            .order_by(distance_expr.asc())
            .limit(max(top_k * 3, 12))
        ).all()
        candidates = [(row[0], _blended_score(query_tokens, row[0], float(row[1]))) for row in rows]
    else:
        chunks = db.scalars(base_stmt).all()
        candidates = [
            (
                chunk,
                _blended_score(
                    query_tokens, chunk, _cosine_similarity(query_vec, chunk.embedding or [])
                ),
            )
            for chunk in chunks
        ]

    candidates.sort(key=lambda pair: pair[1], reverse=True)
    selected: list[RetrievedChunk] = []
    seen_texts: set[str] = set()
    for chunk, score in candidates:
        if score < min_score:
            continue
        norm_text = " ".join(chunk.content.split()).lower()
        if norm_text in seen_texts:
            continue
        seen_texts.add(norm_text)
        selected.append(
            RetrievedChunk(
                chunk=chunk,
                version=chunk.version,
                document=chunk.version.document,
                score=score,
            )
        )
        if len(selected) >= top_k:
            break
    return selected
