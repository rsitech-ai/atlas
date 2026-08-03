import Foundation
import Testing

@testable import RSIAtlasCore

@MainActor
struct ResearchCanvasStoreTests {
    @Test
    func loadAutoSelectsOnlyOneEligiblePair() async {
        let context = singleResearchContext()
        let client = RecordingResearchWorkflowClient(context: context)
        let store = ResearchCanvasStore(client: client)

        await store.load()

        #expect(store.phase == .ready)
        #expect(store.selectedDocument?.documentVersionID == context.documents[0].documentVersionID)
        #expect(store.selectedChunkSet?.chunkSetID == context.documents[0].chunkSets[0].chunkSetID)
        #expect(store.canStart == false)
        store.updateQueryText("What does the evidence establish?")
        #expect(store.canStart)
    }

    @Test
    func ambiguousContextRequiresExplicitSelectionAndPreservesItAcrossRefresh() async {
        let first = singleResearchContext().documents[0]
        let second = ResearchEvidenceOption(
            documentVersionID: "canonical:second",
            title: "Second source",
            sourceFilename: "second.pdf",
            publishedAt: "2026-07-28T11:00:00Z",
            chunkSets: [
                ResearchChunkSetOption(
                    chunkSetID: "chunkset:second",
                    strategyID: "parent_child",
                    chunkCount: 3,
                    indexVersionID: UUID(uuidString: "00000000-0000-4000-8000-0000000000dd")!,
                    publicationID: "publication:second",
                    activatedAt: "2026-07-28T11:00:00Z",
                    isCurrent: true
                )
            ]
        )
        let client = RecordingResearchWorkflowClient(
            context: ResearchContextProjection(documents: [first, second])
        )
        let store = ResearchCanvasStore(client: client)

        await store.load()
        #expect(store.selectedDocument == nil)
        #expect(store.selectedChunkSet == nil)

        store.selectDocument(second)
        #expect(store.selectedDocument?.id == second.id)
        #expect(store.selectedChunkSet?.id == second.chunkSets[0].id)

        await store.load()
        #expect(store.selectedDocument?.id == second.id)
        #expect(store.selectedChunkSet?.id == second.chunkSets[0].id)

        client.contextValue = ResearchContextProjection(documents: [first])
        await store.load()
        #expect(store.selectedDocument?.id == first.id)
        #expect(store.selectedChunkSet?.id == first.chunkSets[0].id)
    }

    @Test
    func startAndOpenUseDurableDetailProjection() async throws {
        let detail = try researchDetailFixture()
        let client = RecordingResearchWorkflowClient(
            context: singleResearchContext(),
            detail: detail
        )
        let store = ResearchCanvasStore(client: client)
        await store.load()
        store.updateQueryText("When do token unlocks begin?")
        store.updateTitle("Unlock review")

        await store.start()

        #expect(store.detail == detail)
        #expect(store.phase == .awaitingReview)
        #expect(client.startedRequests.count == 1)
        #expect(
            client.startedRequests[0].documentVersionID == store.selectedDocument?.documentVersionID
        )
        #expect(client.startedRequests[0].chunkSetID == store.selectedChunkSet?.chunkSetID)

        store.selectCitation(detail.citations[0])
        #expect(store.selectedCitation?.id == detail.citations[0].id)
        await store.openWorkflow(detail.checkpoint.workflowID)
        #expect(client.openedWorkflowIDs.last == detail.checkpoint.workflowID)
    }

    @Test
    func blankRationaleCannotDecideAndRetryReusesDecisionIdentity() async throws {
        let detail = try researchDetailFixture()
        let client = RecordingResearchWorkflowClient(
            context: singleResearchContext(),
            detail: detail
        )
        client.decisionFailuresRemaining = 1
        let store = ResearchCanvasStore(client: client)
        await store.load()
        await store.openWorkflow(detail.checkpoint.workflowID)

        store.updateRationale("   ")
        #expect(store.canDecide == false)
        await store.decide(.approve)
        #expect(client.decisionIDs.isEmpty)

        store.updateRationale("The exact citation supports this report.")
        #expect(store.canDecide)
        await store.decide(.approve)
        #expect(store.phase == .failedRecoverably(message: "temporary failure"))
        await store.decide(.approve)

        #expect(client.decisionIDs.count == 2)
        #expect(client.decisionIDs[0] == client.decisionIDs[1])
    }

    @Test
    func repeatedRepairFailureOnlyAllowsNonPublishingDisposition() async throws {
        let detail = try failedRepairDetailFixture()
        let client = RecordingResearchWorkflowClient(
            context: singleResearchContext(),
            detail: detail
        )
        let store = ResearchCanvasStore(client: client)
        await store.load()
        await store.openWorkflow(detail.checkpoint.workflowID)
        store.updateRationale("The second repair still fails citation validation.")

        #expect(store.phase == .repairReviewRequired)
        #expect(store.canDecide)
        await store.decide(.approve)
        #expect(client.decisionActions.isEmpty)
        #expect(
            store.phase
                == .failedRecoverably(
                message: "A failed repair candidate cannot be approved."
            )
        )

        await store.decide(.markUnresolved)
        #expect(client.decisionActions == [.markUnresolved])
    }

    @Test
    func pendingRepairEditsOnlyAffectedSectionsAndSubmitsScopedChanges() async throws {
        let detail = try pendingRepairDetailFixture()
        let client = RecordingResearchWorkflowClient(
            context: singleResearchContext(),
            detail: detail
        )
        let store = ResearchCanvasStore(client: client)
        await store.load()
        await store.openWorkflow(detail.checkpoint.workflowID)

        #expect(store.pendingRepairCycle?.task.affectedSectionIDs == ["findings"])
        #expect(store.repairSections.map(\.sectionID) == ["findings"])
        #expect(store.canSubmitRepair == false)
        store.updateRepairTitle(sectionID: "summary", value: "Must remain frozen")
        #expect(store.repairTitles["summary"] == nil)
        store.updateRepairTitle(sectionID: "findings", value: "Qualified findings")
        #expect(store.canSubmitRepair)

        await store.submitRepair()

        #expect(client.submittedRepairEdits.count == 1)
        #expect(client.submittedRepairEdits[0].map(\.sectionID) == ["findings"])
        #expect(client.submittedRepairEdits[0][0].title == "Qualified findings")
        #expect(client.submittedExpandedRunIDs[0] == nil)
    }

    @Test
    func evidenceRepairRequiresPacketExpansionBeforeScopedSubmission() async throws {
        let detail = try pendingRepairDetailFixture(failureKind: "missing_citation")
        let client = RecordingResearchWorkflowClient(
            context: singleResearchContext(),
            detail: detail
        )
        let store = ResearchCanvasStore(client: client)
        await store.load()
        await store.openWorkflow(detail.checkpoint.workflowID)

        #expect(store.repairRequiresRetrieval)
        #expect(store.canSubmitRepair == false)
        store.updateRepairQueryText("Find exact primary support for the claim.")
        #expect(store.canExpandRepairEvidence)
        await store.expandRepairEvidence()

        #expect(client.repairExpansionRequests.count == 1)
        #expect(client.repairExpansionRequests[0].subjectIDs == ["protocol:test"])
        #expect(client.repairExpansionRequests[0].documentVersionIDs == ["canonical:first"])
        #expect(store.repairPacketExpansion?.outcome == .packet)
        #expect(store.canSubmitRepair)
        await store.submitRepair()
        #expect(
            client.regeneratedExpandedRunIDs[0]
                == "retrievalrun:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"
        )
        #expect(client.submittedRepairEdits.isEmpty)
    }

    @Test
    func refreshFailureRetainsLastSuccessfulContextAndSelection() async {
        let client = RecordingResearchWorkflowClient(context: singleResearchContext())
        let store = ResearchCanvasStore(client: client)
        await store.load()
        let selectedID = store.selectedDocument?.id

        client.contextFailure = true
        await store.load()

        #expect(store.selectedDocument?.id == selectedID)
        #expect(store.context?.documents.count == 1)
        #expect(store.phase == .failedRecoverably(message: "temporary failure"))
    }
}

private enum ResearchStoreTestError: Error, LocalizedError {
    case temporary

    var errorDescription: String? { "temporary failure" }
}

private final class RecordingResearchWorkflowClient: ResearchWorkflowing, @unchecked Sendable {
    private let lock = NSLock()
    var contextValue: ResearchContextProjection
    var detailValue: ResearchWorkflowDetail?
    var attempts: [ResearchWorkflowAttempt] = []
    var contextFailure = false
    var decisionFailuresRemaining = 0

    private(set) var startedRequests: [ResearchStartRequest] = []
    private(set) var openedWorkflowIDs: [UUID] = []
    private(set) var decisionIDs: [UUID] = []
    private(set) var decisionActions: [ResearchReviewAction] = []
    private(set) var repairExpansionRequests: [ResearchRepairRetrievalRequest] = []
    private(set) var submittedRepairEdits: [[ResearchRepairSectionEdit]] = []
    private(set) var submittedExpandedRunIDs: [String?] = []
    private(set) var regeneratedExpandedRunIDs: [String] = []

    init(
        context: ResearchContextProjection,
        detail: ResearchWorkflowDetail? = nil
    ) {
        contextValue = context
        detailValue = detail
    }

    func context() async throws -> ResearchContextProjection {
        try lock.withLock {
            if contextFailure { throw ResearchStoreTestError.temporary }
            return contextValue
        }
    }

    func detail(workflowID: UUID) async throws -> ResearchWorkflowDetail {
        try lock.withLock {
            openedWorkflowIDs.append(workflowID)
            guard let detailValue else { throw ResearchStoreTestError.temporary }
            return detailValue
        }
    }

    func start(_ request: ResearchStartRequest) async throws -> ResearchWorkflowResponse {
        try lock.withLock {
            startedRequests.append(request)
            guard let detailValue else { throw ResearchStoreTestError.temporary }
            return ResearchWorkflowResponse(checkpoint: detailValue.checkpoint, interrupted: true)
        }
    }

    func resume(workflowID: UUID) async throws -> ResearchWorkflowResponse {
        try lock.withLock {
            guard let detailValue else { throw ResearchStoreTestError.temporary }
            return ResearchWorkflowResponse(checkpoint: detailValue.checkpoint, interrupted: true)
        }
    }

    func decide(
        workflowID: UUID,
        action: ResearchReviewAction,
        rationale: String,
        decisionID: UUID
    ) async throws -> ResearchWorkflowResponse {
        try lock.withLock {
            decisionIDs.append(decisionID)
            decisionActions.append(action)
            if decisionFailuresRemaining > 0 {
                decisionFailuresRemaining -= 1
                throw ResearchStoreTestError.temporary
            }
            guard let detailValue else { throw ResearchStoreTestError.temporary }
            return ResearchWorkflowResponse(checkpoint: detailValue.checkpoint, interrupted: false)
        }
    }

    func expandRepairRetrieval(
        workflowID: UUID,
        taskID: String,
        request: ResearchRepairRetrievalRequest
    ) async throws -> ResearchRepairRetrievalExpansion {
        try lock.withLock {
            repairExpansionRequests.append(request)
            return try JSONDecoder().decode(
                ResearchRepairRetrievalExpansion.self,
                from: Data(
                    """
                    {
                      "expansion_id": "report-repair-retrieval:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
                      "task_id": "\(taskID)",
                      "expanded_run_id": "retrievalrun:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
                      "strategy": "exact_citation_search",
                      "outcome": "packet",
                      "packet_id": "evidencepacket:dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd",
                      "created_at": "2026-08-03T12:00:00Z"
                    }
                    """.utf8
                )
            )
        }
    }

    func submitRepairEdits(
        workflowID: UUID,
        taskID: String,
        edits: [ResearchRepairSectionEdit],
        expandedRunID: String?
    ) async throws -> ResearchRepairSubmission {
        try lock.withLock {
            submittedRepairEdits.append(edits)
            submittedExpandedRunIDs.append(expandedRunID)
            return try repairSubmission(taskID: taskID)
        }
    }

    func regenerateRepair(
        workflowID: UUID,
        taskID: String,
        expandedRunID: String
    ) async throws -> ResearchRepairSubmission {
        try lock.withLock {
            regeneratedExpandedRunIDs.append(expandedRunID)
            return try repairSubmission(taskID: taskID)
        }
    }

    private func repairSubmission(taskID: String) throws -> ResearchRepairSubmission {
        try JSONDecoder().decode(
                ResearchRepairSubmission.self,
                from: Data(
                    """
                    {
                      "task": {
                        "task_id": "\(taskID)",
                        "original_report_id": "report:4444444444444444444444444444444444444444444444444444444444444444",
                        "round_number": 1,
                        "failure_kind": "overstrong_wording",
                        "affected_section_ids": ["findings"],
                        "deterministic_failure_codes": ["unsupported_claim"],
                        "prior_revalidation_id": null
                      },
                      "assessment": {
                        "assessment_id": "report-repair-assessment:eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee",
                        "candidate_report_id": "report:ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff",
                        "next_round_allowed": true,
                        "evaluated_at": "2026-08-03T12:01:00Z"
                      },
                      "revalidation": {
                        "revalidation_id": "report-repair-revalidation:1111111111111111111111111111111111111111111111111111111111111111",
                        "outcome": "passed",
                        "next_action": "review_repaired_report",
                        "deterministic_failure_codes": [],
                        "evaluated_at": "2026-08-03T12:01:00Z"
                      }
                    }
                    """.utf8
                )
            )
    }

    func list() async throws -> [ResearchWorkflowAttempt] {
        lock.withLock { attempts }
    }
}

private func singleResearchContext() -> ResearchContextProjection {
    ResearchContextProjection(
        documents: [
            ResearchEvidenceOption(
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
        ]
    )
}

private func researchDetailFixture() throws -> ResearchWorkflowDetail {
    let url = try #require(
        Bundle.module.url(forResource: "research_workflow_detail_v1", withExtension: "json")
    )
    return try JSONDecoder().decode(
        ResearchWorkflowDetail.self,
        from: Data(contentsOf: url)
    )
}

private func failedRepairDetailFixture() throws -> ResearchWorkflowDetail {
    let url = try #require(
        Bundle.module.url(forResource: "research_workflow_detail_v1", withExtension: "json")
    )
    var object = try #require(
        JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any]
    )
    var checkpoint = try #require(object["checkpoint"] as? [String: Any])
    checkpoint["step"] = "repair_review_required"
    checkpoint["repair_task_id"] =
        "report-repair:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    checkpoint["repair_revalidation_id"] =
        "report-repair-revalidation:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    checkpoint["numerical_validation_id"] = nil
    checkpoint["citation_validation_id"] = nil
    checkpoint["lineage_validation_id"] = nil
    object["checkpoint"] = checkpoint
    return try JSONDecoder().decode(
        ResearchWorkflowDetail.self,
        from: JSONSerialization.data(withJSONObject: object)
    )
}

private func pendingRepairDetailFixture(
    failureKind: String = "overstrong_wording"
) throws -> ResearchWorkflowDetail {
    let url = try #require(
        Bundle.module.url(forResource: "research_workflow_detail_v1", withExtension: "json")
    )
    var object = try #require(
        JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any]
    )
    var cycles = try #require(object["repair_cycles"] as? [[String: Any]])
    var task = try #require(cycles[0]["task"] as? [String: Any])
    task["failure_kind"] = failureKind
    cycles[0]["task"] = task
    cycles[0]["assessment"] = NSNull()
    cycles[0]["revalidation"] = NSNull()
    cycles[0]["retrieval_expansions"] = []
    object["repair_cycles"] = cycles
    return try JSONDecoder().decode(
        ResearchWorkflowDetail.self,
        from: JSONSerialization.data(withJSONObject: object)
    )
}
