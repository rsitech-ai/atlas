"""Fail-closed deterministic citation-source and cutoff replay."""

from __future__ import annotations

from datetime import datetime

from rsi_atlas_contracts import (
    CitationBinding,
    CitationDependency,
    CitationDependencyValidation,
    CitationRole,
    CitationSourceMaterial,
    EvidencePacket,
    FusedEvidenceItem,
    ReportDraft,
    ResearchAssertion,
    RetrievalExecutionSnapshot,
    citation_dependency_id,
    citation_dependency_validation_hash,
    report_numerical_content_hash,
)

VALIDATOR_VERSION = "rsi-atlas-citation-dependency-validator/1.0.0"


class CitationDependencyValidatorError(ValueError):
    """Raised when a citation cannot replay exact stored source dependencies."""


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
            report_content_hash=content_hash,
            retrieval_snapshot_hash=snapshot.snapshot_hash,
            dependencies=frozen_dependencies,
            validator_version=VALIDATOR_VERSION,
        )
        return CitationDependencyValidation(
            validation_id=f"citation-dependency-validation:{validation_hash}",
            report_id=report.report_id,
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
    ) -> CitationDependencyValidation:
        frozen = CitationDependencyValidation.model_validate_json(validation.model_dump_json())
        source_by_material = {
            item.source_material.material_id: item.source_material for item in frozen.dependencies
        }
        reproduced = self.validate(
            report=report,
            snapshot=snapshot,
            sources=tuple(source_by_material.values()),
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
