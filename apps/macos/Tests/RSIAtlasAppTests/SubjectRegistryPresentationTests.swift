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
}
