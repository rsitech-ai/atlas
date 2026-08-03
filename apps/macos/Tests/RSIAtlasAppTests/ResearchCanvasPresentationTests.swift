import Foundation
import Testing

@testable import RSIAtlasApp
@testable import RSIAtlasCore

struct ResearchCanvasPresentationTests {
    @Test
    func explainsWhyResearchCannotStart() {
        #expect(
            ResearchCanvasCopy.startDisabledReason(
                query: "Question",
                selectedDocument: nil,
                selectedChunkSet: nil
            ) == "Select published evidence before starting."
        )
        #expect(
            ResearchCanvasCopy.startDisabledReason(
                query: "  ",
                selectedDocument: singleDocument,
                selectedChunkSet: singleDocument.chunkSets[0]
            ) == "Enter a research question before starting."
        )
        #expect(
            ResearchCanvasCopy.startDisabledReason(
                query: "Question",
                selectedDocument: singleDocument,
                selectedChunkSet: singleDocument.chunkSets[0]
            ) == nil
        )
    }

    @Test
    func presentsReviewAndCitationIssueStateInPlainLanguage() {
        #expect(
            ResearchCanvasCopy.reviewStatus(detail(step: .awaitingHuman))
                == "Awaiting analyst review"
        )
        #expect(
            ResearchCanvasCopy.reviewStatus(detail(step: .completed))
                == "Analyst review complete"
        )
        #expect(
            ResearchCanvasCopy.reviewStatus(detail(step: .repairReviewRequired))
                == "Second repair failed; disposition required"
        )
        #expect(
            ResearchCanvasCopy.issueLabel(.citationChunkMissing)
                == "The cited source chunk is unavailable. Approval is blocked."
        )
        #expect(
            ResearchCanvasCopy.issueLabel(.citationExcerptHashMismatch)
                == "The cited excerpt no longer matches its stored evidence. Approval is blocked."
        )
    }

    @Test
    func exposesStableResearchAccessibilityNamespaces() {
        #expect(ResearchAccessibility.canvas == "research.canvas")
        #expect(ResearchAccessibility.evidenceList == "research.evidence.list")
        #expect(ResearchAccessibility.query == "research.workflow.query")
        #expect(ResearchAccessibility.start == "research.workflow.start")
        #expect(ResearchAccessibility.report == "research.report.detail")
        #expect(ResearchAccessibility.reportVersions == "research.report.versions")
        #expect(ResearchAccessibility.repairHistory == "research.report.repair-history")
        #expect(ResearchAccessibility.repairEditor == "research.report.repair-editor")
        #expect(ResearchAccessibility.repairQuery == "research.report.repair-query")
        #expect(ResearchAccessibility.repairExpand == "research.report.repair-expand")
        #expect(ResearchAccessibility.repairSubmit == "research.report.repair-submit")
        #expect(ResearchAccessibility.rationale == "research.report.rationale")
        #expect(ResearchAccessibility.approve == "research.report.approve")
        #expect(ResearchAccessibility.markUnresolved == "research.report.mark-unresolved")
    }
}

private let singleDocument = ResearchEvidenceOption(
    documentVersionID: "canonical:first",
    title: "Protocol paper",
    sourceFilename: "protocol.pdf",
    publishedAt: "2026-07-28T10:00:00Z",
    chunkSets: [
        ResearchChunkSetOption(
            chunkSetID: "chunkset:first",
            strategyID: "parent_child",
            chunkCount: 8,
            indexVersionID: UUID(uuidString: "00000000-0000-4000-8000-0000000000cc")!,
            publicationID: "publication:first",
            activatedAt: "2026-07-28T10:00:00Z",
            isCurrent: true
        )
    ]
)

private func detail(step: ResearchWorkflowStep) -> ResearchWorkflowDetail {
    ResearchWorkflowDetail(
        checkpoint: ResearchWorkflowCheckpoint(
            workflowID: UUID(uuidString: "595fbb4f-f2a2-0f28-73ed-22aa2fd3e3fa")!,
            queryID: UUID(uuidString: "00000000-0000-4000-8000-0000000000aa")!,
            step: step,
            runID: nil,
            packetID: nil,
            findingTaskID: nil,
            reportID: nil,
            numericalValidationID: nil,
            citationValidationID: nil,
            lineageValidationID: nil,
            repairTaskID: nil,
            repairRevalidationID: nil,
            detail: "",
            updatedAt: "2026-07-28T10:00:00Z"
        ),
        title: "Protocol review",
        query: nil,
        packet: nil,
        abstention: nil,
        finding: nil,
        report: nil,
        reportVersions: [],
        repairCycles: [],
        citations: [],
        issues: [],
        review: nil
    )
}
