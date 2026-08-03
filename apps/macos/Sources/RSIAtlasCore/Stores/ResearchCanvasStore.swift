import Foundation
import Observation

public enum ResearchCanvasPhase: Sendable, Equatable {
    case loadingContext
    case contextUnavailable(message: String)
    case ready
    case starting
    case running
    case interrupted
    case awaitingReview
    case repairReviewRequired
    case expandingRepairEvidence
    case submittingRepair
    case deciding
    case completed
    case abstained(reason: String)
    case failedRecoverably(message: String)
}

@MainActor
@Observable
public final class ResearchCanvasStore {
    public private(set) var phase: ResearchCanvasPhase = .loadingContext
    public private(set) var context: ResearchContextProjection?
    public private(set) var detail: ResearchWorkflowDetail?
    public private(set) var recent: [ResearchWorkflowAttempt] = []
    public private(set) var selectedDocument: ResearchEvidenceOption?
    public private(set) var selectedChunkSet: ResearchChunkSetOption?
    public private(set) var selectedCitation: ResolvedResearchCitation?
    public private(set) var queryText = ""
    public private(set) var title = "Research draft"
    public private(set) var rationale = ""
    public private(set) var repairQueryText = ""
    public private(set) var repairTitles: [String: String] = [:]
    public private(set) var repairProse: [String: String] = [:]

    private let client: any ResearchWorkflowing
    private var pendingDecisionID: UUID?
    private var pendingDecisionAction: ResearchReviewAction?
    private var pendingDecisionRationale: String?
    private var hydratedRepairTaskID: String?
    private var repairExpansionOverride: ResearchRepairRetrievalExpansion?

    public init(client: any ResearchWorkflowing) {
        self.client = client
    }

    public var checkpoint: ResearchWorkflowCheckpoint? { detail?.checkpoint }
    public var documentVersionID: String { selectedDocument?.documentVersionID ?? "" }
    public var chunkSetID: String { selectedChunkSet?.chunkSetID ?? "" }

    public var isBusy: Bool {
        switch phase {
        case .loadingContext, .starting, .running, .deciding, .expandingRepairEvidence,
            .submittingRepair:
            true
        default:
            false
        }
    }

    public var canStart: Bool {
        !isBusy
            && !queryText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            && selectedDocument != nil
            && selectedChunkSet != nil
    }

    public var canDecide: Bool {
        !isBusy
            && (detail?.checkpoint.step == .awaitingHuman
                || detail?.checkpoint.step == .repairReviewRequired)
            && !trimmedRationale.isEmpty
            && trimmedRationale.count <= 1_000
    }

    public var pendingRepairCycle: ResearchRepairCycle? {
        detail?.repairCycles.last(where: { $0.assessment == nil && $0.revalidation == nil })
    }

    public var repairSections: [ResearchReportSection] {
        guard let task = pendingRepairCycle?.task else { return [] }
        return originalReport(for: task)?.sections.filter {
            task.affectedSectionIDs.contains($0.sectionID)
        } ?? []
    }

    public var repairRequiresRetrieval: Bool {
        guard let kind = pendingRepairCycle?.task.failureKind else { return false }
        return Self.retrievalRepairKinds.contains(kind)
    }

    public var repairPacketExpansion: ResearchRepairRetrievalExpansion? {
        if let repairExpansionOverride,
            repairExpansionOverride.taskID == pendingRepairCycle?.task.taskID,
            repairExpansionOverride.outcome == .packet
        {
            return repairExpansionOverride
        }
        return pendingRepairCycle?.retrievalExpansions.last(where: { $0.outcome == .packet })
    }

    public var canExpandRepairEvidence: Bool {
        guard !isBusy, repairRequiresRetrieval, pendingRepairCycle != nil,
            let query = detail?.query
        else { return false }
        return !repairQueryText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            && (1...4).contains(query.documentVersionIDs.count)
            && query.documentVersionIDs.count == query.chunkSetIDs.count
            && pendingRepairCycle?.retrievalExpansions.count ?? 0 < 4
    }

    public var canSubmitRepair: Bool {
        guard !isBusy, pendingRepairCycle != nil else { return false }
        if repairRequiresRetrieval {
            return repairPacketExpansion != nil
        }
        guard !currentRepairEdits.isEmpty else { return false }
        return currentRepairEdits.allSatisfy {
            let title = $0.title.trimmingCharacters(in: .whitespacesAndNewlines)
            let prose = $0.prose.trimmingCharacters(in: .whitespacesAndNewlines)
            return !title.isEmpty && title.count <= 120 && !prose.isEmpty && prose.count <= 8_000
        }
    }

    public var statusMessage: String {
        switch phase {
        case .loadingContext:
            "Loading published research evidence…"
        case .contextUnavailable(let message):
            message
        case .ready:
            context?.documents.isEmpty == false
                ? "Published evidence is ready for a research question."
                : "No published evidence is available for research."
        case .starting:
            "Starting deterministic local research…"
        case .running:
            "Continuing the durable research workflow…"
        case .interrupted:
            "The durable workflow can be resumed from its persisted checkpoint."
        case .awaitingReview:
            "The cited report is awaiting analyst review."
        case .repairReviewRequired:
            "The second repair still failed validation. Record a non-publishing disposition."
        case .expandingRepairEvidence:
            "Running one bounded evidence query for this repair…"
        case .submittingRepair:
            "Submitting scoped edits for deterministic revalidation…"
        case .deciding:
            "Recording the immutable analyst decision…"
        case .completed:
            "The analyst review is complete."
        case .abstained(let reason):
            "Research abstained: \(reason)"
        case .failedRecoverably(let message):
            message
        }
    }

    public func updateQueryText(_ value: String) {
        queryText = value
    }

    public func updateTitle(_ value: String) {
        title = value
    }

    public func updateRationale(_ value: String) {
        rationale = value
        let trimmed = value.trimmingCharacters(in: .whitespacesAndNewlines)
        if pendingDecisionRationale != trimmed {
            resetPendingDecision()
        }
    }

    public func updateRepairQueryText(_ value: String) {
        repairQueryText = value
    }

    public func updateRepairTitle(sectionID: String, value: String) {
        guard pendingRepairCycle?.task.affectedSectionIDs.contains(sectionID) == true else {
            return
        }
        repairTitles[sectionID] = value
    }

    public func updateRepairProse(sectionID: String, value: String) {
        guard pendingRepairCycle?.task.affectedSectionIDs.contains(sectionID) == true else {
            return
        }
        repairProse[sectionID] = value
    }

    public func selectDocument(_ document: ResearchEvidenceOption?) {
        selectedDocument = document
        guard let document else {
            selectedChunkSet = nil
            return
        }
        if let selectedChunkSet,
           document.chunkSets.contains(where: { $0.id == selectedChunkSet.id })
        {
            return
        }
        selectedChunkSet = document.chunkSets.count == 1 ? document.chunkSets[0] : nil
    }

    public func selectChunkSet(_ chunkSet: ResearchChunkSetOption?) {
        guard let chunkSet else {
            selectedChunkSet = nil
            return
        }
        guard selectedDocument?.chunkSets.contains(where: { $0.id == chunkSet.id }) == true else {
            return
        }
        selectedChunkSet = chunkSet
    }

    public func selectCitation(_ citation: ResolvedResearchCitation?) {
        selectedCitation = citation
    }

    public func load() async {
        let hadProjection = context != nil
        if !hadProjection {
            phase = .loadingContext
        }
        do {
            let loadedContext = try await client.context()
            context = loadedContext
            reconcileSelection(with: loadedContext)
            recent = try await client.list()
            phase = detail.map(phase(for:)) ?? .ready
        } catch {
            phase =
                hadProjection || context != nil
                ? .failedRecoverably(message: error.localizedDescription)
                : .contextUnavailable(message: error.localizedDescription)
        }
    }

    public func refresh() async {
        await load()
    }

    public func start() async {
        guard canStart, let selectedDocument, let selectedChunkSet else { return }
        phase = .starting
        let request = ResearchStartRequest(
            queryText: queryText.trimmingCharacters(in: .whitespacesAndNewlines),
            title: normalizedTitle,
            documentVersionID: selectedDocument.documentVersionID,
            chunkSetID: selectedChunkSet.chunkSetID
        )
        do {
            let response = try await client.start(request)
            try await hydrate(workflowID: response.checkpoint.workflowID)
            recent = (try? await client.list()) ?? recent
        } catch {
            phase = .failedRecoverably(message: error.localizedDescription)
        }
    }

    public func openWorkflow(_ workflowID: UUID) async {
        guard !isBusy else { return }
        phase = .running
        do {
            try await hydrate(workflowID: workflowID)
        } catch {
            phase = .failedRecoverably(message: error.localizedDescription)
        }
    }

    public func resume() async {
        guard !isBusy, let workflowID = detail?.checkpoint.workflowID else { return }
        phase = .running
        do {
            let response = try await client.resume(workflowID: workflowID)
            try await hydrate(workflowID: response.checkpoint.workflowID)
            recent = (try? await client.list()) ?? recent
        } catch {
            phase = .failedRecoverably(message: error.localizedDescription)
        }
    }

    public func decide(_ action: ResearchReviewAction) async {
        guard canDecide, let workflowID = detail?.checkpoint.workflowID else { return }
        if detail?.checkpoint.step == .repairReviewRequired,
           ![.reject, .markUnresolved].contains(action)
        {
            phase = .failedRecoverably(
                message: "A failed repair candidate cannot be approved."
            )
            return
        }
        if action == .approve, detail?.issues.isEmpty == false {
            phase = .failedRecoverably(
                message: "Resolve the citation issues before approving this report."
            )
            return
        }
        let rationale = trimmedRationale
        let decisionID = decisionID(for: action, rationale: rationale)
        phase = .deciding
        do {
            let response = try await client.decide(
                workflowID: workflowID,
                action: action,
                rationale: rationale,
                decisionID: decisionID
            )
            try await hydrate(workflowID: response.checkpoint.workflowID)
            recent = (try? await client.list()) ?? recent
        } catch {
            phase = .failedRecoverably(message: error.localizedDescription)
        }
    }

    public func expandRepairEvidence() async {
        guard canExpandRepairEvidence,
            let workflowID = detail?.checkpoint.workflowID,
            let taskID = pendingRepairCycle?.task.taskID,
            let query = detail?.query
        else { return }
        phase = .expandingRepairEvidence
        do {
            repairExpansionOverride = try await client.expandRepairRetrieval(
                workflowID: workflowID,
                taskID: taskID,
                request: ResearchRepairRetrievalRequest(
                    queryText: repairQueryText.trimmingCharacters(in: .whitespacesAndNewlines),
                    subjectIDs: query.subjectIDs ?? [],
                    documentVersionIDs: query.documentVersionIDs,
                    chunkSetIDs: query.chunkSetIDs
                )
            )
            try await hydrate(workflowID: workflowID)
        } catch {
            phase = .failedRecoverably(message: error.localizedDescription)
        }
    }

    public func submitRepair() async {
        guard canSubmitRepair,
            let workflowID = detail?.checkpoint.workflowID,
            let taskID = pendingRepairCycle?.task.taskID
        else { return }
        phase = .submittingRepair
        do {
            if repairRequiresRetrieval, let expandedRunID = repairPacketExpansion?.expandedRunID {
                _ = try await client.regenerateRepair(
                    workflowID: workflowID,
                    taskID: taskID,
                    expandedRunID: expandedRunID
                )
            } else {
                _ = try await client.submitRepairEdits(
                    workflowID: workflowID,
                    taskID: taskID,
                    edits: currentRepairEdits,
                    expandedRunID: nil
                )
            }
            try await hydrate(workflowID: workflowID)
            recent = (try? await client.list()) ?? recent
        } catch {
            phase = .failedRecoverably(message: error.localizedDescription)
        }
    }

    public func updateDocumentVersionID(_ value: String) {
        let normalized = value.trimmingCharacters(in: .whitespacesAndNewlines)
        selectDocument(context?.documents.first(where: { $0.documentVersionID == normalized }))
    }

    public func updateChunkSetID(_ value: String) {
        let normalized = value.trimmingCharacters(in: .whitespacesAndNewlines)
        selectChunkSet(selectedDocument?.chunkSets.first(where: { $0.chunkSetID == normalized }))
    }

    public func decide(action: String, rationale: String) async {
        guard let action = ResearchReviewAction(rawValue: action) else { return }
        updateRationale(rationale)
        await decide(action)
    }

    private var normalizedTitle: String {
        let value = title.trimmingCharacters(in: .whitespacesAndNewlines)
        return value.isEmpty ? "Research draft" : value
    }

    private var trimmedRationale: String {
        rationale.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    private var currentRepairEdits: [ResearchRepairSectionEdit] {
        repairSections.compactMap { section in
            let title = repairTitles[section.sectionID] ?? section.title
            let prose = repairProse[section.sectionID] ?? section.prose
            guard title != section.title || prose != section.prose else { return nil }
            return ResearchRepairSectionEdit(
                sectionID: section.sectionID,
                title: title,
                prose: prose
            )
        }
    }

    private static let retrievalRepairKinds: Set<String> = [
        "missing_citation",
        "missing_contradiction",
        "stale_evidence",
        "entity_mismatch",
    ]

    private func originalReport(for task: ResearchRepairTask) -> ResearchReportDraft? {
        detail?.reportVersions.first(where: { $0.reportID == task.originalReportID })
            ?? (detail?.report?.reportID == task.originalReportID ? detail?.report : nil)
    }

    private func reconcileSelection(with newContext: ResearchContextProjection) {
        if let selectedDocument,
           let preservedDocument = newContext.documents.first(where: {
               $0.documentVersionID == selectedDocument.documentVersionID
           })
        {
            let preservedChunk = selectedChunkSet.flatMap { selected in
                preservedDocument.chunkSets.first(where: { $0.chunkSetID == selected.chunkSetID })
            }
            self.selectedDocument = preservedDocument
            selectedChunkSet =
                preservedChunk
                ?? (preservedDocument.chunkSets.count == 1 ? preservedDocument.chunkSets[0] : nil)
            return
        }

        let pairs = newContext.documents.flatMap { document in
            document.chunkSets.map { (document, $0) }
        }
        guard pairs.count == 1, let only = pairs.first else {
            selectedDocument = nil
            selectedChunkSet = nil
            return
        }
        selectedDocument = only.0
        selectedChunkSet = only.1
    }

    private func hydrate(workflowID: UUID) async throws {
        let hydrated = try await client.detail(workflowID: workflowID)
        detail = hydrated
        hydrateRepairState(from: hydrated)
        if let selectedCitation,
           !hydrated.citations.contains(where: { $0.id == selectedCitation.id })
        {
            self.selectedCitation = nil
        }
        phase = phase(for: hydrated)
    }

    private func hydrateRepairState(from detail: ResearchWorkflowDetail) {
        guard
            let cycle = detail.repairCycles.last(where: {
                $0.assessment == nil && $0.revalidation == nil
            })
        else {
            hydratedRepairTaskID = nil
            repairExpansionOverride = nil
            repairTitles = [:]
            repairProse = [:]
            repairQueryText = ""
            return
        }
        if let projected = cycle.retrievalExpansions.last(where: { $0.outcome == .packet }) {
            repairExpansionOverride = projected
        }
        guard hydratedRepairTaskID != cycle.task.taskID else { return }
        hydratedRepairTaskID = cycle.task.taskID
        repairExpansionOverride = cycle.retrievalExpansions.last(where: { $0.outcome == .packet })
        guard let original = originalReport(for: cycle.task) else {
            repairTitles = [:]
            repairProse = [:]
            return
        }
        let affected = Set(cycle.task.affectedSectionIDs)
        repairTitles = Dictionary(
            uniqueKeysWithValues: original.sections.filter {
                affected.contains($0.sectionID)
            }.map { ($0.sectionID, $0.title) }
        )
        repairProse = Dictionary(
            uniqueKeysWithValues: original.sections.filter {
                affected.contains($0.sectionID)
            }.map { ($0.sectionID, $0.prose) }
        )
    }

    private func phase(for detail: ResearchWorkflowDetail) -> ResearchCanvasPhase {
        if let abstention = detail.abstention {
            return .abstained(reason: abstention.reason)
        }
        switch detail.checkpoint.step {
        case .awaitingHuman:
            return .awaitingReview
        case .repairReviewRequired:
            return .repairReviewRequired
        case .completed:
            return .completed
        case .aborted:
            return .failedRecoverably(message: detail.checkpoint.detail)
        case .planned, .retrieved, .specialistDone, .drafted, .numericallyValidated,
             .citationsValidated, .lineageValidated:
            return .interrupted
        }
    }

    private func decisionID(
        for action: ResearchReviewAction,
        rationale: String
    ) -> UUID {
        if pendingDecisionAction == action,
           pendingDecisionRationale == rationale,
           let pendingDecisionID
        {
            return pendingDecisionID
        }
        let identifier = UUID()
        pendingDecisionAction = action
        pendingDecisionRationale = rationale
        pendingDecisionID = identifier
        return identifier
    }

    private func resetPendingDecision() {
        pendingDecisionID = nil
        pendingDecisionAction = nil
        pendingDecisionRationale = nil
    }
}
