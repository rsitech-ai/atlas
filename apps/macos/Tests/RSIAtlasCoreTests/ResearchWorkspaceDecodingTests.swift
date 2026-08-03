import Foundation
import Testing

@testable import RSIAtlasCore

struct ResearchWorkspaceDecodingTests {
    @Test
    func contextFixtureDecodesEligibleEvidence() throws {
        let context = try decodeFixture(
            "research_context_v1",
            as: ResearchContextProjection.self
        )

        #expect(context.documents.count == 1)
        #expect(context.documents[0].title == "Protocol whitepaper")
        #expect(context.documents[0].chunkSets[0].isCurrent)
        #expect(context.documents[0].chunkSets[0].chunkCount == 8)
    }

    @Test
    func workflowDetailFixtureDecodesReportAndResolvedCitation() throws {
        let detail = try decodeFixture(
            "research_workflow_detail_v1",
            as: ResearchWorkflowDetail.self
        )

        #expect(detail.checkpoint.step == .awaitingHuman)
        #expect(detail.report?.assertions.count == 1)
        #expect(detail.report?.version == 1)
        #expect(detail.reportVersions.count == 1)
        #expect(detail.repairCycles[0].task.roundNumber == 1)
        #expect(detail.repairCycles[0].task.originalReportID == detail.report?.reportID)
        #expect(detail.repairCycles[0].revalidation?.nextAction == .startSecondRepair)
        #expect(detail.repairCycles[0].retrievalExpansions.count == 1)
        #expect(detail.repairCycles[0].retrievalExpansions[0].outcome == .packet)
        #expect(detail.citations[0].pageNumbers == [1])
        #expect(detail.citations[0].componentRanks[0].dataPlane == .denseDocument)
        #expect(detail.issues.isEmpty)
    }

    @Test
    func decodesDurableNumericalValidationCheckpoint() throws {
        let step = try JSONDecoder().decode(
            ResearchWorkflowStep.self,
            from: Data(#""numerically_validated""#.utf8)
        )

        #expect(step == .numericallyValidated)
    }

    @Test
    func decodesDurableSentenceLineageCheckpoint() throws {
        let step = try JSONDecoder().decode(
            ResearchWorkflowStep.self,
            from: Data(#""lineage_validated""#.utf8)
        )

        #expect(step == .lineageValidated)
    }

    @Test
    func decodesDurableCitationDependencyCheckpoint() throws {
        let step = try JSONDecoder().decode(
            ResearchWorkflowStep.self,
            from: Data(#""citations_validated""#.utf8)
        )

        #expect(step == .citationsValidated)
    }

    @Test
    func decodesRepairRetrievalAbstentionWithoutAuthorizingAPacket() throws {
        let outcome = try JSONDecoder().decode(
            ResearchRetrievalOutcome.self,
            from: Data(#""abstain""#.utf8)
        )

        #expect(outcome == .abstain)
    }

    private func decodeFixture<T: Decodable>(
        _ name: String,
        as type: T.Type
    ) throws -> T {
        let url = try #require(Bundle.module.url(forResource: name, withExtension: "json"))
        return try JSONDecoder().decode(type, from: Data(contentsOf: url))
    }
}
