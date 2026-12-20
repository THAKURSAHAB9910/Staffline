import hashlib
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from pypdf import PdfReader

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


class EmbeddingProvider(Protocol):
    provider_name: str
    dimensions: int

    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...


class DeterministicHashEmbeddingProvider:
    """Deterministic 64-dim hashed token+bigram embedding provider for local and CI testing."""

    provider_name = "deterministic_hash_v1"
    dimensions = 64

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


def get_embedding_provider() -> EmbeddingProvider:
    return DeterministicHashEmbeddingProvider()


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
