import Foundation
import Testing

@testable import RSIAtlasApp
@testable import RSIAtlasCore

struct SubjectRegistryPresentationTests {
    @Test
    func dossierCategoriesNameEveryNormativeAuthorityWithoutInventingData() {
        let cards = SubjectDossierCategoryPresentation.cards

        #expect(cards.map(\.title) == [
            "Documents",
            "Tokenomics",
            "Security",
            "Governance",
            "Treasury",
            "Development",
            "Chain",
            "Market",
            "Claims",
            "Contradictions",
            "Alerts",
            "Research",
        ])
        #expect(cards.allSatisfy { $0.value == "Unavailable" })
        #expect(cards.allSatisfy { $0.detail.contains("not connected") })
        #expect(Set(cards.map(\.accessibilityIdentifier)).count == 12)
    }

    @Test
    func relationshipAndRegistryCopyDistinguishEmptyFromUnavailable() {
        #expect(SubjectRelationshipPresentation.value(for: .empty) == "No relationships")
        #expect(SubjectRelationshipPresentation.value(for: .unavailable) == "Unavailable")
        #expect(SubjectRegistryAccessibility.loading == "subjects.loading")
        #expect(SubjectRegistryAccessibility.empty == "subjects.empty")
        #expect(SubjectRegistryAccessibility.failure == "subjects.failure")
        #expect(SubjectRegistryAccessibility.stale == "subjects.stale")
        #expect(SubjectRegistryAccessibility.retry == "subjects.retry")
    }

    @Test
    func relationshipLabelsPreserveDirectionFromTheSelectedSubject() {
        #expect(
            SubjectRelationshipPresentation.directionLabel(
                type: .operatesOn,
                selectedIsSource: true
            ) == "Operates on"
        )
        #expect(
            SubjectRelationshipPresentation.directionLabel(
                type: .operatesOn,
                selectedIsSource: false
            ) == "Operated on by"
        )
        #expect(
            SubjectRelationshipPresentation.directionLabel(
                type: .governedBy,
                selectedIsSource: false
            ) == "Governs"
        )
        #expect(
            SubjectRelationshipPresentation.directionLabel(
                type: .competesWith,
                selectedIsSource: false
            ) == "Competes with"
        )
    }

    @Test
    func documentCopyDistinguishesActiveEmptyAndUnavailableAuthority() throws {
        #expect(SubjectDocumentPresentation.value(for: .empty) == "No linked documents")
        #expect(SubjectDocumentPresentation.value(for: .unavailable) == "Unavailable")
        #expect(
            SubjectDocumentPresentation.value(
                for: .available(
                    try SubjectRecord.decoder.decode(
                        [SubjectDocumentBinding].self,
                        from: presentationSubjectDocumentData()
                    )
                )
            ) == "1 active document"
        )
    }
}

private func presentationSubjectDocumentData() -> Data {
    Data(
        """
        [{"schema_version":"1.0.0","context":{"tenant_id":"11111111-1111-4111-8111-111111111111","workspace_id":"22222222-2222-4222-8222-222222222222","actor_id":"33333333-3333-4333-8333-333333333333","trace_id":"44444444-4444-4444-8444-444444444444"},"binding_id":"subjectdoc:dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd","subject_id":"subject:55555555555545558555555555555555","document_version_id":"canonical:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","chunk_set_id":"chunkset:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","index_version_id":"66666666-6666-4666-8666-666666666666","publication_id":"publication:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc","title":"Uniswap evidence","source_filename":"Uniswap evidence.pdf","chunk_count":8,"activated_at":"2026-08-03T18:00:00Z","role":"primary","resolution_confidence":1.0,"evidence_refs":["sha256:eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee"],"recorded_at":"2026-08-03T18:00:00Z"}]
        """.utf8
    )
}
