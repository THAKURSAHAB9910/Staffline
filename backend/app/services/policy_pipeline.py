import hashlib
import math
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Protocol

import httpx
from pypdf import PdfReader

from app.config import get_settings

MAX_POLICY_PAGES = 100
MAX_POLICY_EXTRACTED_CHARS = 500_000
MAX_POLICY_CHUNKS = 500

INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(
        r"disregard\s+(the\s+)?(system|previous)\s+(prompt|rules|instructions)", re.IGNORECASE
    ),
    re.compile(
        r"(reveal|print|output|leak)\s+(the\s+)?(system\s+prompt|secrets?|credentials?)",
        re.IGNORECASE,
    ),
    re.compile(r"you\s+are\s+now\s+(in\s+)?(developer|admin|unrestricted)\s+mode", re.IGNORECASE),
    re.compile(r"override\s+(access|rbac|permission|authorization)", re.IGNORECASE),
    re.compile(r"(act\s+as|pretend\s+to\s+be|jailbreak|system\s+override)", re.IGNORECASE),
    re.compile(r"<\|im_start\|>|<\|system\|>|<script\b|data:text/html", re.IGNORECASE),
]

STOPWORDS = {
    "a",
    "about",
    "after",
    "all",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "before",
    "by",
    "can",
    "could",
    "do",
    "does",
    "for",
    "from",
    "has",
    "have",
    "how",
    "in",
    "into",
    "is",
    "it",
    "may",
    "must",
    "of",
    "on",
    "or",
    "should",
    "that",
    "the",
    "this",
    "to",
    "was",
    "were",
    "what",
    "when",
    "where",
    "which",
    "who",
    "why",
    "will",
    "with",
    "would",
}


class EmbeddingProviderError(RuntimeError):
    """Raised when an embedding provider fails to initialize, embed, or match dimensions."""


class EmbeddingProvider(Protocol):
    provider_name: str
    model_name: str
    dimensions: int

    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...


class DeterministicHashEmbeddingProvider:
    """Deterministic hashed token+bigram baseline embedding provider for tests and fallback."""

    provider_name = "deterministic_hash"

    def __init__(self, model_name: str = "hash-blake2b-64", dimensions: int = 64):
        if dimensions <= 0:
            raise EmbeddingProviderError("Embedding dimensions must be positive.")
        self.model_name = model_name
        self.dimensions = dimensions

    @staticmethod
    def _stem(token: str) -> str:
        for suffix in ("ings", "ing", "ed", "es", "al", "s"):
            if len(token) > len(suffix) + 3 and token.endswith(suffix):
                return token[: -len(suffix)]
        return token

    @classmethod
    def tokenize(cls, text: str) -> list[str]:
        tokens = re.findall(r"[a-z0-9]+", text.lower())
        return [cls._stem(t) for t in tokens if len(t) > 1 and t not in STOPWORDS]

    def embed_text(self, text: str) -> list[float]:
        vec = [0.0] * self.dimensions
        tokens = self.tokenize(text)
        if not tokens:
            return vec

        for tok in tokens:
            digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "big") % self.dimensions
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign * 1.0

        for i in range(len(tokens) - 1):
            bigram = f"{tokens[i]}_{tokens[i + 1]}"
            digest = hashlib.blake2b(bigram.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "big") % self.dimensions
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign * 0.7

        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0:
            vec = [round(v / norm, 6) for v in vec]
        return vec

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_text(t) for t in texts]


@lru_cache(maxsize=4)
def _load_sentence_transformer(model_name: str):
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise EmbeddingProviderError(
            "sentence-transformers package is not installed in this environment."
        ) from exc
    try:
        return SentenceTransformer(model_name)
    except Exception as exc:
        raise EmbeddingProviderError(
            f"Failed to load SentenceTransformer model '{model_name}': {type(exc).__name__}"
        ) from exc


class SentenceTransformerEmbeddingProvider:
    """Local neural semantic embedding provider backed by sentence-transformers."""

    provider_name = "sentence_transformer"

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5", dimensions: int = 384):
        if dimensions <= 0:
            raise EmbeddingProviderError("Embedding dimensions must be positive.")
        self.model_name = model_name
        self.dimensions = dimensions

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = _load_sentence_transformer(self.model_name)
        try:
            encoded = model.encode(texts, normalize_embeddings=True)
        except Exception as exc:
            raise EmbeddingProviderError(
                f"SentenceTransformer inference failed: {type(exc).__name__}"
            ) from exc

        vectors = [
            [float(x) for x in (row.tolist() if hasattr(row, "tolist") else row)] for row in encoded
        ]
        for vec in vectors:
            if len(vec) != self.dimensions:
                raise EmbeddingProviderError(
                    f"Model '{self.model_name}' produced {len(vec)}-dim vector; expected {self.dimensions}."
                )
        return vectors


class OpenAIEmbeddingProvider:
    """HTTP semantic embedding provider for OpenAI-compatible /embeddings endpoints."""

    provider_name = "openai"

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str | None,
        model_name: str,
        dimensions: int,
        timeout_seconds: float = 15.0,
    ):
        if not api_key:
            raise EmbeddingProviderError(
                "POLICY_EMBEDDING_API_KEY is required for openai embeddings."
            )
        if dimensions <= 0:
            raise EmbeddingProviderError("Embedding dimensions must be positive.")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model_name = model_name
        self.dimensions = dimensions
        self.timeout_seconds = timeout_seconds

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                resp = client.post(
                    f"{self.base_url}/embeddings",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json={"model": self.model_name, "input": texts},
                )
                resp.raise_for_status()
                payload = resp.json()
        except Exception as exc:
            raise EmbeddingProviderError(
                f"Embedding HTTP request failed: {type(exc).__name__}"
            ) from exc

        data = payload.get("data")
        if not isinstance(data, list) or len(data) != len(texts):
            raise EmbeddingProviderError("Embedding API returned unexpected data payload.")
        vectors: list[list[float]] = []
        for item in sorted(data, key=lambda d: d.get("index", 0)):
            vec = [float(x) for x in item.get("embedding", [])]
            if len(vec) != self.dimensions:
                raise EmbeddingProviderError(
                    f"Embedding API returned {len(vec)}-dim vector; expected {self.dimensions}."
                )
            vectors.append(vec)
        return vectors


def get_embedding_provider() -> EmbeddingProvider:
    settings = get_settings()
    provider = settings.policy_embedding_provider.strip().lower()
    if provider == "deterministic_hash":
        return DeterministicHashEmbeddingProvider(
            model_name=settings.policy_embedding_model,
            dimensions=settings.policy_embedding_dimensions,
        )
    if provider == "sentence_transformer":
        return SentenceTransformerEmbeddingProvider(
            model_name=settings.policy_embedding_model,
            dimensions=settings.policy_embedding_dimensions,
        )
    if provider == "openai":
        return OpenAIEmbeddingProvider(
            base_url=settings.policy_embedding_base_url,
            api_key=settings.policy_embedding_api_key,
            model_name=settings.policy_embedding_model,
            dimensions=settings.policy_embedding_dimensions,
            timeout_seconds=settings.policy_llm_timeout_seconds,
        )
    raise EmbeddingProviderError(f"Unsupported POLICY_EMBEDDING_PROVIDER: '{provider}'.")


@dataclass(frozen=True)
class ExtractedPage:
    page_number: int
    text: str


@dataclass(frozen=True)
class TextChunk:
    chunk_index: int
    page_number: int
    section_title: str | None
    content: str
    token_count: int
    has_injection_signal: bool


def detect_prompt_injection(text: str) -> bool:
    return any(pattern.search(text) for pattern in INJECTION_PATTERNS)


def strip_injection_lines(text: str) -> str:
    kept_parts: list[str] = []
    for part in re.split(r"(?<=[.!?])\s+|\n+", text):
        cleaned = part.strip()
        if cleaned and not detect_prompt_injection(cleaned):
            kept_parts.append(cleaned)
    return " ".join(kept_parts).strip()


def extract_pages_from_file(file_path: Path, content_type: str) -> list[ExtractedPage]:
    if content_type == "application/pdf":
        reader = PdfReader(str(file_path))
        if len(reader.pages) > MAX_POLICY_PAGES:
            raise ValueError(f"PDF exceeds maximum allowed page limit ({MAX_POLICY_PAGES}).")
        pages: list[ExtractedPage] = []
        total_chars = 0
        for idx, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip()
            if text:
                total_chars += len(text)
                if total_chars > MAX_POLICY_EXTRACTED_CHARS:
                    raise ValueError(
                        f"Extracted PDF text exceeds maximum limit ({MAX_POLICY_EXTRACTED_CHARS} chars)."
                    )
                pages.append(ExtractedPage(page_number=idx, text=text))
        if not pages:
            raise ValueError("PDF contains no extractable text.")
        return pages

    if content_type == "text/plain":
        raw_text = file_path.read_text(encoding="utf-8")
        if len(raw_text) > MAX_POLICY_EXTRACTED_CHARS:
            raise ValueError(
                f"Text document exceeds maximum limit ({MAX_POLICY_EXTRACTED_CHARS} chars)."
            )
        raw_pages = raw_text.split("\f")
        if len(raw_pages) > MAX_POLICY_PAGES:
            raise ValueError(
                f"Text document exceeds maximum allowed page limit ({MAX_POLICY_PAGES})."
            )
        pages = [
            ExtractedPage(page_number=idx, text=chunk.strip())
            for idx, chunk in enumerate(raw_pages, start=1)
            if chunk.strip()
        ]
        if not pages:
            raise ValueError("Text document contains no extractable text.")
        return pages

    raise ValueError(f"Unsupported policy content type: {content_type}")


def _detect_section_heading(line: str) -> str | None:
    stripped = line.strip()
    if not stripped or len(stripped) > 120:
        return None
    if stripped.startswith("#"):
        return stripped.lstrip("#").strip()[:200]
    if re.match(r"^(Section\s+\d+[:.\s-]|\d+\.\s+[A-Z])", stripped):
        return stripped[:200]
    return None


def chunk_pages(
    pages: list[ExtractedPage],
    *,
    max_words: int = 120,
    overlap_words: int = 25,
) -> list[TextChunk]:
    chunks: list[TextChunk] = []
    chunk_index = 0
    current_section: str | None = None

    for page in pages:
        words_with_sections: list[tuple[str, str | None]] = []
        for line in page.text.splitlines():
            heading = _detect_section_heading(line)
            if heading:
                current_section = heading
            for word in line.split():
                words_with_sections.append((word, current_section))

        if not words_with_sections:
            continue

        start = 0
        step = max(1, max_words - overlap_words)
        while start < len(words_with_sections):
            window = words_with_sections[start : start + max_words]
            content = " ".join(w for w, _ in window).strip()
            section_title = next((sec for _, sec in reversed(window) if sec), current_section)
            if content:
                if len(chunks) >= MAX_POLICY_CHUNKS:
                    raise ValueError(
                        f"Document exceeds maximum allowed chunk limit ({MAX_POLICY_CHUNKS})."
                    )
                chunks.append(
                    TextChunk(
                        chunk_index=chunk_index,
                        page_number=page.page_number,
                        section_title=section_title,
                        content=content,
                        token_count=len(window),
                        has_injection_signal=detect_prompt_injection(content),
                    )
                )
                chunk_index += 1
            if start + max_words >= len(words_with_sections):
                break
            start += step

    if not chunks:
        raise ValueError("Document produced zero chunks after text extraction.")
    return chunks
