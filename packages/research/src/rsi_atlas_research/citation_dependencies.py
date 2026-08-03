"""Fail-closed deterministic citation-source and cutoff replay."""

from __future__ import annotations

from datetime import datetime
from json import dumps
from typing import Protocol

from rsi_atlas_contracts import (
    ArtifactCommandContext,
    ChunkSetManifest,
    CitationBinding,
    CitationDependency,
    CitationDependencyValidation,
    CitationRole,
    CitationSourceMaterial,
    DocumentProcessingLifecycle,
    EvidencePacket,
    FusedEvidenceItem,
    ReportDraft,
    ResearchAssertion,
    RetrievalExecutionSnapshot,
    RetrievalPublicationManifest,
    citation_dependency_id,
    citation_dependency_validation_hash,
    citation_source_material_id,
    report_numerical_content_hash,
)

VALIDATOR_VERSION = "rsi-atlas-citation-dependency-validator/1.0.0"


class CitationDependencyValidatorError(ValueError):
    """Raised when a citation cannot replay exact stored source dependencies."""


class CitationSourceResolverError(RuntimeError):
    """Raised when immutable chunk/publication source state cannot be resolved."""


class CitationSourceResolver(Protocol):
    def resolve(
        self,
        *,
        context: ArtifactCommandContext,
        item: FusedEvidenceItem,
    ) -> CitationSourceMaterial: ...


class StoredCitationSourceResolver:
    """Resolve and type-check citation material from immutable processing manifests."""

    def __init__(self, *, processing: object) -> None:
        self._processing = processing

    def resolve(
        self,
        *,
        context: ArtifactCommandContext,
        item: FusedEvidenceItem,
    ) -> CitationSourceMaterial:
        command = ArtifactCommandContext.model_validate(context)
        chunk_payload = self._processing.get_chunk_set_manifest(  # type: ignore[attr-defined]
            context=command,
            chunk_set_id=item.chunk_set_id,
        )
        if chunk_payload is None:
            raise CitationSourceResolverError("citation chunk-set manifest is missing")
        try:
            chunk_manifest = ChunkSetManifest.model_validate_json(dumps(chunk_payload))
        except ValueError as error:
            raise CitationSourceResolverError("citation chunk-set manifest is invalid") from error
        publication_payload = self._processing.get_retrieval_publication_manifest(  # type: ignore[attr-defined]
            context=command,
            index_version_id=item.index_version_id,
            lifecycle=DocumentProcessingLifecycle.PUBLISHED,
        )
        if publication_payload is None:
            raise CitationSourceResolverError("citation publication manifest is missing")
        try:
            publication = RetrievalPublicationManifest.model_validate_json(
                dumps(publication_payload)
            )
        except ValueError as error:
            raise CitationSourceResolverError("citation publication manifest is invalid") from error
        self._validate_manifest_scope(
            context=command,
            item=item,
            chunk_manifest=chunk_manifest,
            publication=publication,
        )
        chunk = next(
            (
                candidate
                for candidate in chunk_manifest.chunk_set.chunks
                if candidate.chunk_id == item.chunk_id
            ),
            None,
        )
        if chunk is None:
            raise CitationSourceResolverError("citation chunk is missing from chunk set")
        if chunk.text_hash != item.excerpt_hash:
            raise CitationSourceResolverError("citation chunk hash differs from packet")
        artifact_id = str(chunk_manifest.chunk_set_artifact.artifact_id)
        material_id = citation_source_material_id(
            chunk_id=chunk.chunk_id,
            chunk_text_hash=chunk.text_hash,
            source_element_ids=chunk.source_element_ids,
            page_numbers=chunk.page_numbers,
            document_version_id=chunk_manifest.document_version_id,
            chunk_set_id=chunk_manifest.chunk_set.chunk_set_id,
            chunk_set_content_hash=chunk_manifest.chunk_set_content_hash,
            chunk_set_artifact_id=artifact_id,
            chunk_set_artifact_digest=chunk_manifest.chunk_set_artifact.digest,
            chunk_set_recorded_at=chunk_manifest.recorded_at,
            publication_id=publication.publication_id,
            index_version_id=item.index_version_id,
            publication_recorded_at=publication.recorded_at,
        )
        return CitationSourceMaterial(
            material_id=material_id,
            chunk_id=chunk.chunk_id,
            chunk_text_hash=chunk.text_hash,
            source_element_ids=chunk.source_element_ids,
            page_numbers=chunk.page_numbers,
            document_version_id=chunk_manifest.document_version_id,
            chunk_set_id=chunk_manifest.chunk_set.chunk_set_id,
            chunk_set_content_hash=chunk_manifest.chunk_set_content_hash,
            chunk_set_artifact_id=artifact_id,
            chunk_set_artifact_digest=chunk_manifest.chunk_set_artifact.digest,
            chunk_set_recorded_at=chunk_manifest.recorded_at,
            publication_id=publication.publication_id,
            index_version_id=item.index_version_id,
            publication_recorded_at=publication.recorded_at,
        )

    @staticmethod
    def _validate_manifest_scope(
        *,
        context: ArtifactCommandContext,
        item: FusedEvidenceItem,
        chunk_manifest: ChunkSetManifest,
        publication: RetrievalPublicationManifest,
    ) -> None:
        for candidate_context in (chunk_manifest.context, publication.context):
            if (
                candidate_context.tenant_id != context.tenant_id
                or candidate_context.workspace_id != context.workspace_id
            ):
                raise CitationSourceResolverError(
                    "citation source manifest context does not match command"
                )
        if (
            chunk_manifest.document_version_id != item.document_version_id
            or chunk_manifest.chunk_set.chunk_set_id != item.chunk_set_id
            or publication.document_version_id != item.document_version_id
            or publication.chunk_set_id != item.chunk_set_id
            or publication.publication_id != item.publication_id
        ):
            raise CitationSourceResolverError(
                "citation source manifest identities do not match packet"
            )


class CitationDependencyValidator:
    """Replay each report citation against one frozen retrieval and source state."""

    def validate(
        self,
        *,
        report: ReportDraft,
        snapshot: RetrievalExecutionSnapshot,
        sources: tuple[CitationSourceMaterial, ...],
        validated_at: datetime,
    ) -> CitationDependencyValidation:
        report = ReportDraft.model_validate_json(report.model_dump_json())
        snapshot = RetrievalExecutionSnapshot.model_validate_json(snapshot.model_dump_json())
        sources = tuple(
            CitationSourceMaterial.model_validate_json(item.model_dump_json()) for item in sources
        )
        if not isinstance(snapshot.result, EvidencePacket):
            raise CitationDependencyValidatorError(
                "citation validation requires a frozen evidence packet"
            )
        packet = snapshot.result
        self._validate_report_snapshot(report=report, snapshot=snapshot, packet=packet)

        source_by_chunk = {item.chunk_id: item for item in sources}
        if len(source_by_chunk) != len(sources):
            raise CitationDependencyValidatorError("citation sources must have unique chunks")
        item_by_chunk = {item.chunk_id: item for item in packet.items}
        assertion_by_id = {item.assertion_id: item for item in report.assertions}
        dependencies: list[CitationDependency] = []
        consumed_chunks: set[str] = set()

        for citation in report.citations:
            assertion = assertion_by_id[citation.assertion_id]
            item = item_by_chunk.get(citation.chunk_id)
            if item is None:
                raise CitationDependencyValidatorError(
                    "citation chunk is absent from frozen evidence packet"
                )
            source = source_by_chunk.get(citation.chunk_id)
            if source is None:
                raise CitationDependencyValidatorError(
                    "citation chunk has no stored source material"
                )
            self._validate_assertion_scope(
                assertion_subjects=assertion.subject_ids,
                query_subjects=snapshot.query.subject_ids,
            )
            self._validate_role(
                citation_role=citation.role,
                chunk_id=citation.chunk_id,
                assertion=assertion,
            )
            self._validate_source(
                citation=citation,
                item=item,
                source=source,
                snapshot=snapshot,
                packet=packet,
            )
            dependency_id = citation_dependency_id(
                citation_id=citation.citation_id,
                assertion_id=assertion.assertion_id,
                source_material_id=source.material_id,
                run_id=report.run_id,
                retrieval_snapshot_hash=snapshot.snapshot_hash,
                packet_id=packet.packet_id,
                cutoff_hash=packet.cutoff.manifest_hash,
                locator=citation.locator,
                excerpt_hash=citation.excerpt_hash,
                subject_ids=assertion.subject_ids,
            )
            dependencies.append(
                CitationDependency(
                    dependency_id=dependency_id,
                    citation_id=citation.citation_id,
                    assertion_id=assertion.assertion_id,
                    source_material=source,
                    run_id=report.run_id,
                    retrieval_snapshot_hash=snapshot.snapshot_hash,
                    packet_id=packet.packet_id,
                    cutoff_hash=packet.cutoff.manifest_hash,
                    locator=citation.locator,
                    excerpt_hash=citation.excerpt_hash,
                    subject_ids=assertion.subject_ids,
                )
            )
            consumed_chunks.add(source.chunk_id)

        if consumed_chunks != set(source_by_chunk):
            raise CitationDependencyValidatorError("unused citation source material")
        frozen_dependencies = tuple(dependencies)
        content_hash = report_numerical_content_hash(report)
        validation_hash = citation_dependency_validation_hash(
            report_id=report.report_id,
            run_id=report.run_id,
            report_content_hash=content_hash,
            retrieval_snapshot_hash=snapshot.snapshot_hash,
            dependencies=frozen_dependencies,
            validator_version=VALIDATOR_VERSION,
        )
        return CitationDependencyValidation(
            validation_id=f"citation-dependency-validation:{validation_hash}",
            report_id=report.report_id,
            run_id=report.run_id,
            report_content_hash=content_hash,
            retrieval_snapshot_hash=snapshot.snapshot_hash,
            dependencies=frozen_dependencies,
            validator_version=VALIDATOR_VERSION,
            passed=True,
            validation_hash=validation_hash,
            validated_at=validated_at,
        )

    def revalidate(
        self,
        *,
        report: ReportDraft,
        snapshot: RetrievalExecutionSnapshot,
        validation: CitationDependencyValidation,
        sources: tuple[CitationSourceMaterial, ...] | None = None,
    ) -> CitationDependencyValidation:
        frozen = CitationDependencyValidation.model_validate_json(validation.model_dump_json())
        resolved_sources = sources
        if resolved_sources is None:
            source_by_material = {
                item.source_material.material_id: item.source_material
                for item in frozen.dependencies
            }
            resolved_sources = tuple(source_by_material.values())
        reproduced = self.validate(
            report=report,
            snapshot=snapshot,
            sources=resolved_sources,
            validated_at=frozen.validated_at,
        )
        if reproduced != frozen:
            raise CitationDependencyValidatorError(
                "stored citation dependency validation does not reproduce exactly"
            )
        return frozen

    @staticmethod
    def _validate_report_snapshot(
        *,
        report: ReportDraft,
        snapshot: RetrievalExecutionSnapshot,
        packet: EvidencePacket,
    ) -> None:
        if report.run_id != packet.run_id:
            raise CitationDependencyValidatorError("report retrieval run does not match snapshot")
        if (
            report.context.tenant_id != snapshot.query.context.tenant_id
            or report.context.workspace_id != snapshot.query.context.workspace_id
        ):
            raise CitationDependencyValidatorError("report context does not match snapshot")
        cutoff = packet.cutoff
        if (
            cutoff.effective_as_of != snapshot.query.as_of
            or cutoff.document_cutoff != snapshot.query.as_of
        ):
            raise CitationDependencyValidatorError("retrieval cutoff does not match query as-of")

    @staticmethod
    def _validate_assertion_scope(
        *,
        assertion_subjects: tuple[str, ...],
        query_subjects: tuple[str, ...],
    ) -> None:
        if query_subjects and not assertion_subjects:
            raise CitationDependencyValidatorError("assertion subject scope is missing")
        if not set(assertion_subjects).issubset(query_subjects):
            raise CitationDependencyValidatorError("assertion subject scope exceeds query")

    @staticmethod
    def _validate_role(
        *,
        citation_role: CitationRole,
        chunk_id: str,
        assertion: ResearchAssertion,
    ) -> None:
        supporting = assertion.supporting_chunk_ids
        contradictory = assertion.contradictory_chunk_ids
        if citation_role is CitationRole.CONTRADICTION:
            if chunk_id not in contradictory:
                raise CitationDependencyValidatorError(
                    "contradiction citation is absent from assertion conflicts"
                )
        elif chunk_id not in supporting:
            raise CitationDependencyValidatorError(
                "citation chunk is absent from assertion support"
            )

    @staticmethod
    def _validate_source(
        *,
        citation: CitationBinding,
        item: FusedEvidenceItem,
        source: CitationSourceMaterial,
        snapshot: RetrievalExecutionSnapshot,
        packet: EvidencePacket,
    ) -> None:
        expected_locator = f"chunk:{source.chunk_id}:fusion_rank:{item.fusion_rank}"
        if citation.locator != expected_locator:
            raise CitationDependencyValidatorError("citation locator does not match frozen rank")
        if (
            citation.excerpt_hash != item.excerpt_hash
            or citation.excerpt_hash != source.chunk_text_hash
        ):
            raise CitationDependencyValidatorError("citation excerpt hash does not match chunk")
        if (
            item.document_version_id != source.document_version_id
            or item.chunk_set_id != source.chunk_set_id
            or item.publication_id != source.publication_id
            or item.index_version_id != source.index_version_id
        ):
            raise CitationDependencyValidatorError("citation source identities do not match packet")
        if source.document_version_id not in snapshot.query.document_version_ids:
            raise CitationDependencyValidatorError("citation document is outside query scope")
        if source.chunk_set_id not in snapshot.query.chunk_set_ids:
            raise CitationDependencyValidatorError("citation chunk set is outside query scope")
        if source.publication_id not in packet.cutoff.publication_ids:
            raise CitationDependencyValidatorError("citation publication is outside cutoff")
        if source.index_version_id not in packet.cutoff.index_version_ids:
            raise CitationDependencyValidatorError("citation index is outside cutoff")
        if (
            source.chunk_set_recorded_at > packet.cutoff.document_cutoff
            or source.publication_recorded_at > packet.cutoff.document_cutoff
        ):
            raise CitationDependencyValidatorError(
                "citation source was recorded after document cutoff"
            )
