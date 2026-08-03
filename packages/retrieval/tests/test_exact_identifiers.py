"""Exact chain-identifier query tests."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from rsi_atlas_contracts import ArtifactCommandContext, RetrievalDataPlane
from rsi_atlas_retrieval.search import HybridCandidateGenerator

DOCUMENT_VERSION_ID = "canonical:" + ("a" * 64)
CHUNK_SET_ID = "chunkset:" + ("b" * 64)


class _ExactProcessing:
    def __init__(self, *, expected_identifier: str) -> None:
        self._expected_identifier = expected_identifier

    def search_exact_active_ranked(self, *, identifier_value: str, **kwargs):
        del kwargs
        if identifier_value != self._expected_identifier:
            return []
        return [
            {
                "body": f"Exact identifier {self._expected_identifier}",
                "chunk_id": "chunk:" + ("c" * 64),
                "index_version_id": UUID("00000000-0000-4000-8000-000000000001"),
                "publication_id": "publication:" + ("d" * 64),
                "score": 1.0,
            }
        ]


@pytest.mark.parametrize(
    ("query_identifier", "canonical_identifier"),
    (
        (
            "0xAbcDef0123456789AbcDef0123456789AbcDef01",
            "0xabcdef0123456789abcdef0123456789abcdef01",
        ),
        (
            "So11111111111111111111111111111111111111112",
            "So11111111111111111111111111111111111111112",
        ),
        ("A1" * 32, "a1" * 32),
        ("1BoatSLRHtKNngkdXEeobR76b53LETtpyT", "1BoatSLRHtKNngkdXEeobR76b53LETtpyT"),
        (
            "BC1QW508D6QEJXTDG4Y5R3ZARVARY0C5XW7KV8F3T4",
            "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4",
        ),
    ),
)
def test_exact_retrieval_recognizes_supported_chain_identifier_query(
    query_identifier: str,
    canonical_identifier: str,
) -> None:
    context = ArtifactCommandContext(
        tenant_id=uuid4(),
        workspace_id=uuid4(),
        actor_id=uuid4(),
        trace_id=uuid4(),
    )
    generator = HybridCandidateGenerator(  # type: ignore[arg-type]
        processing=_ExactProcessing(expected_identifier=canonical_identifier)
    )

    candidates = generator.generate_exact(
        context=context,
        document_version_id=DOCUMENT_VERSION_ID,
        chunk_set_id=CHUNK_SET_ID,
        query_text=f"Explain {query_identifier}",
    )

    assert len(candidates) == 1
    assert candidates[0].data_plane is RetrievalDataPlane.EXACT_IDENTIFIER
    assert candidates[0].text_preview == f"Exact identifier {canonical_identifier}"
