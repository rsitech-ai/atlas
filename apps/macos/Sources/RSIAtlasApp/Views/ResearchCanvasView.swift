import AppKit
import RSIAtlasCore
import SwiftUI

enum ResearchAccessibility {
    static let canvas = "research.canvas"
    static let evidenceList = "research.evidence.list"
    static let query = "research.workflow.query"
    static let title = "research.workflow.title"
    static let start = "research.workflow.start"
    static let status = "research.workflow.status"
    static let report = "research.report.detail"
    static let reportVersions = "research.report.versions"
    static let repairHistory = "research.report.repair-history"
    static let repairEditor = "research.report.repair-editor"
    static let repairQuery = "research.report.repair-query"
    static let repairExpand = "research.report.repair-expand"
    static let repairSubmit = "research.report.repair-submit"
    static let rationale = "research.report.rationale"
    static let approve = "research.report.approve"
    static let reject = "research.report.reject"
    static let markUnresolved = "research.report.mark-unresolved"
}

enum ResearchCanvasCopy {
    static func startDisabledReason(
        query: String,
        selectedDocument: ResearchEvidenceOption?,
        selectedChunkSet: ResearchChunkSetOption?
    ) -> String? {
        guard selectedDocument != nil, selectedChunkSet != nil else {
            return "Select published evidence before starting."
        }
        guard !query.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            return "Enter a research question before starting."
        }
        return nil
    }

    static func reviewStatus(_ detail: ResearchWorkflowDetail) -> String {
        if detail.review != nil || detail.checkpoint.step == .completed {
            return "Analyst review complete"
        }
        if detail.checkpoint.step == .awaitingHuman {
            return "Awaiting analyst review"
        }
        if detail.checkpoint.step == .repairReviewRequired {
            return "Second repair failed; disposition required"
        }
        if detail.abstention != nil {
            return "Research abstained"
        }
        return "Workflow \(detail.checkpoint.step.rawValue.replacingOccurrences(of: "_", with: " "))"
    }

    static func issueLabel(_ code: ResearchWorkflowIssueCode) -> String {
        switch code {
        case .citationPacketItemMissing:
            "The citation is missing from the persisted evidence packet. Approval is blocked."
        case .citationExcerptHashMismatch:
            "The cited excerpt no longer matches its stored evidence. Approval is blocked."
        case .citationChunkMissing:
            "The cited source chunk is unavailable. Approval is blocked."
        }
    }
}

struct ResearchCanvasView: View {
    @Bindable var store: ResearchCanvasStore
    let onOpenEvidence: () -> Void
    let onOpenChunks: () -> Void

    @State private var showInspector = false

    init(
        store: ResearchCanvasStore,
        onOpenEvidence: @escaping () -> Void = {},
        onOpenChunks: @escaping () -> Void = {}
    ) {
        self.store = store
        self.onOpenEvidence = onOpenEvidence
        self.onOpenChunks = onOpenChunks
    }

    var body: some View {
        GeometryReader { geometry in
            let usesInspector = geometry.size.width < 940
            HSplitView {
                evidencePane
                    .frame(minWidth: 210, idealWidth: 240, maxWidth: 300)
                workflowPane(usesInspector: usesInspector)
                    .frame(minWidth: 410)
                if !usesInspector {
                    reportPane
                        .frame(minWidth: 300, idealWidth: 340, maxWidth: 420)
                }
            }
            .inspector(isPresented: usesInspector ? $showInspector : .constant(false)) {
                reportPane
                    .inspectorColumnWidth(min: 300, ideal: 340, max: 420)
            }
        }
        .task { await store.load() }
        .accessibilityIdentifier(ResearchAccessibility.canvas)
    }

    private var evidencePane: some View {
        VStack(alignment: .leading, spacing: 0) {
            paneHeader("Published Evidence", systemImage: "doc.text.magnifyingglass")
            if let documents = store.context?.documents, !documents.isEmpty {
                List {
                    ForEach(documents) { document in
                        Section {
                            Button {
                                store.selectDocument(document)
                            } label: {
                                evidenceRow(document)
                            }
                            .buttonStyle(.plain)
                            .accessibilityIdentifier("research.evidence.document.\(document.id)")

                            ForEach(document.chunkSets) { chunkSet in
                                Button {
                                    store.selectDocument(document)
                                    store.selectChunkSet(chunkSet)
                                } label: {
                                    chunkSetRow(chunkSet)
                                }
                                .buttonStyle(.plain)
                                .padding(.leading, 18)
                                .accessibilityIdentifier("research.evidence.chunkset.\(chunkSet.id)")
                            }
                        }
                    }

                    if !store.recent.isEmpty {
                        Section("Recent Workflows") {
                            ForEach(store.recent, id: \.checkpoint.workflowID) { attempt in
                                Button {
                                    Task {
                                        await store.openWorkflow(attempt.checkpoint.workflowID)
                                    }
                                } label: {
                                    VStack(alignment: .leading, spacing: 2) {
                                        Text(attempt.title.isEmpty ? "Untitled" : attempt.title)
                                            .lineLimit(1)
                                        Text(attempt.checkpoint.step.rawValue.replacingOccurrences(
                                            of: "_",
                                            with: " "
                                        ))
                                        .font(.caption)
                                        .foregroundStyle(.secondary)
                                    }
                                }
                                .buttonStyle(.plain)
                            }
                        }
                    }
                }
                .listStyle(.sidebar)
                .accessibilityIdentifier(ResearchAccessibility.evidenceList)
            } else {
                ContentUnavailableView {
                    Label("No published evidence", systemImage: "doc.badge.ellipsis")
                } description: {
                    Text("Import and publish a local document before starting research.")
                } actions: {
                    Button("Open Evidence Import", action: onOpenEvidence)
                }
                .padding()
            }
        }
    }

    private func workflowPane(usesInspector: Bool) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                paneHeader("Research Canvas", systemImage: "scope")
                Spacer()
                if usesInspector, store.detail != nil {
                    Button {
                        showInspector.toggle()
                    } label: {
                        Label("Report", systemImage: "sidebar.trailing")
                    }
                    .accessibilityIdentifier("research.report.toggle")
                    .padding(.trailing, 16)
                }
            }
            Divider()
            ScrollView {
                VStack(alignment: .leading, spacing: 20) {
                    selectedEvidenceSummary
                    questionComposer
                    workflowStatus
                    if let detail = store.detail {
                        stageTimeline(detail)
                        researchOutcome(detail)
                    }
                }
                .padding(20)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
    }

    private var reportPane: some View {
        VStack(alignment: .leading, spacing: 0) {
            paneHeader("Cited Report", systemImage: "doc.richtext")
            Divider()
            if let detail = store.detail {
                ScrollView {
                    VStack(alignment: .leading, spacing: 18) {
                        reportSummary(detail)
                        reportHistory(detail)
                        scopedRepairEditor(detail)
                        workflowIssues(detail)
                        reportAssertions(detail)
                        citationInspector
                        reviewControls(detail)
                    }
                    .padding(16)
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .accessibilityIdentifier(ResearchAccessibility.report)
            } else {
                ContentUnavailableView(
                    "No report selected",
                    systemImage: "doc.text",
                    description: Text("Start or reopen a workflow to inspect its report lineage.")
                )
                .padding()
            }
        }
    }

    private var selectedEvidenceSummary: some View {
        GroupBox("Evidence Scope") {
            if let document = store.selectedDocument, let chunkSet = store.selectedChunkSet {
                VStack(alignment: .leading, spacing: 6) {
                    Label(document.title, systemImage: "doc.text")
                    Text(document.sourceFilename ?? "Local canonical document")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                    LabeledContent("Chunk strategy", value: chunkSet.strategyID)
                    LabeledContent("Published chunks", value: "\(chunkSet.chunkCount)")
                    Button("Inspect chunks", action: onOpenChunks)
                        .controlSize(.small)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            } else {
                Text("Select one published document and chunk set from the evidence pane.")
                    .foregroundStyle(.secondary)
            }
        }
    }

    private var questionComposer: some View {
        GroupBox("Research Question") {
            VStack(alignment: .leading, spacing: 12) {
                TextField(
                    "What should RSI Atlas investigate?",
                    text: Binding(
                        get: { store.queryText },
                        set: { store.updateQueryText($0) }
                    ),
                    axis: .vertical
                )
                .lineLimit(2 ... 5)
                .accessibilityIdentifier(ResearchAccessibility.query)

                TextField(
                    "Report title",
                    text: Binding(
                        get: { store.title },
                        set: { store.updateTitle($0) }
                    )
                )
                .accessibilityIdentifier(ResearchAccessibility.title)

                HStack {
                    Button("Start Research") {
                        Task { await store.start() }
                    }
                    .keyboardShortcut(.return, modifiers: [.command])
                    .disabled(!store.canStart)
                    .accessibilityIdentifier(ResearchAccessibility.start)

                    if case .interrupted = store.phase {
                        Button("Resume") {
                            Task { await store.resume() }
                        }
                        .accessibilityIdentifier("research.workflow.resume")
                    }
                }

                if let reason = ResearchCanvasCopy.startDisabledReason(
                    query: store.queryText,
                    selectedDocument: store.selectedDocument,
                    selectedChunkSet: store.selectedChunkSet
                ), !store.canStart
                {
                    Text(reason)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private var workflowStatus: some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            if store.isBusy {
                ProgressView()
                    .controlSize(.small)
            } else {
                Image(systemName: statusSymbol)
                    .foregroundStyle(statusStyle)
            }
            Text(store.statusMessage)
                .foregroundStyle(.secondary)
            Spacer()
            Button("Refresh") {
                Task { await store.load() }
            }
            .disabled(store.isBusy)
            .controlSize(.small)
        }
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier(ResearchAccessibility.status)
    }

    private func stageTimeline(_ detail: ResearchWorkflowDetail) -> some View {
        GroupBox("Workflow Stages") {
            HStack(spacing: 8) {
                ForEach(ResearchWorkflowStep.visibleStages, id: \.self) { step in
                    Label(
                        step.displayName,
                        systemImage: detail.checkpoint.step.hasReached(step)
                            ? "checkmark.circle.fill"
                            : "circle"
                    )
                    .font(.caption)
                    .foregroundStyle(
                        detail.checkpoint.step.hasReached(step) ? .primary : .secondary
                    )
                    if step != ResearchWorkflowStep.visibleStages.last {
                        Divider().frame(height: 14)
                    }
                }
            }
            .accessibilityIdentifier("research.workflow.stages")
        }
    }

    @ViewBuilder
    private func researchOutcome(_ detail: ResearchWorkflowDetail) -> some View {
        if let abstention = detail.abstention {
            GroupBox("Abstention") {
                VStack(alignment: .leading, spacing: 8) {
                    Text(abstention.reason)
                    coverageRows(abstention.coverage)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
        if let packet = detail.packet {
            GroupBox("Evidence Coverage") {
                VStack(alignment: .leading, spacing: 8) {
                    coverageRows(packet.coverage)
                    if !packet.missingEvidence.isEmpty {
                        Text("Missing: \(packet.missingEvidence.joined(separator: ", "))")
                            .foregroundStyle(.secondary)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
        if let finding = detail.finding {
            GroupBox("Analyst Finding") {
                VStack(alignment: .leading, spacing: 8) {
                    Text(finding.answer)
                    LabeledContent("Status", value: finding.completionStatus.displayName)
                    LabeledContent(
                        "Confidence",
                        value: finding.confidence.formatted(.percent.precision(.fractionLength(0)))
                    )
                    if !finding.uncertainties.isEmpty {
                        Text("Uncertainties")
                            .font(.caption.weight(.semibold))
                        ForEach(finding.uncertainties, id: \.self) {
                            Text("• \($0)")
                                .foregroundStyle(.secondary)
                        }
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
    }

    @ViewBuilder
    private func coverageRows(_ coverage: [ResearchCoverageCell]) -> some View {
        if coverage.isEmpty {
            Text("No coverage requirements were recorded.")
                .foregroundStyle(.secondary)
        } else {
            ForEach(coverage) { cell in
                LabeledContent(cell.requirementID, value: cell.status.displayName)
                    .help(cell.detail)
            }
        }
    }

    private func reportSummary(_ detail: ResearchWorkflowDetail) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(detail.report?.title ?? detail.title)
                .font(.title2.weight(.semibold))
            Text(ResearchCanvasCopy.reviewStatus(detail))
                .foregroundStyle(.secondary)
            if let review = detail.review {
                Label(
                    "\(review.action.displayName): \(review.rationale)",
                    systemImage: review.action == .approve
                        ? "checkmark.seal.fill"
                        : "xmark.seal.fill"
                )
            }
        }
    }

    @ViewBuilder
    private func reportHistory(_ detail: ResearchWorkflowDetail) -> some View {
        if !detail.reportVersions.isEmpty {
            GroupBox("Report Versions") {
                VStack(alignment: .leading, spacing: 10) {
                    ForEach(detail.reportVersions) { version in
                        DisclosureGroup {
                            VStack(alignment: .leading, spacing: 10) {
                                ForEach(version.sections) { section in
                                    VStack(alignment: .leading, spacing: 4) {
                                        Text(section.title)
                                            .font(.caption.weight(.semibold))
                                        Text(section.prose)
                                            .textSelection(.enabled)
                                    }
                                }
                            }
                            .padding(.top, 6)
                        } label: {
                            HStack {
                                Text("Version \(version.version)")
                                Spacer()
                                if version.reportID == detail.report?.reportID {
                                    Text("Workflow")
                                        .font(.caption)
                                        .foregroundStyle(.secondary)
                                }
                            }
                        }
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .accessibilityIdentifier(ResearchAccessibility.reportVersions)
            }
        }
        if !detail.repairCycles.isEmpty {
            GroupBox("Repair History") {
                VStack(alignment: .leading, spacing: 12) {
                    ForEach(detail.repairCycles) { cycle in
                        VStack(alignment: .leading, spacing: 4) {
                            Label(
                                "Round \(cycle.task.roundNumber) · \(cycle.task.failureKind.replacingOccurrences(of: "_", with: " ").capitalized)",
                                systemImage: cycle.revalidation?.outcome == .passed
                                    ? "checkmark.shield"
                                    : "exclamationmark.arrow.triangle.2.circlepath"
                            )
                            if let revalidation = cycle.revalidation {
                                Text(revalidation.nextAction.displayName)
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            } else if cycle.assessment != nil {
                                Text("Candidate awaits complete deterministic revalidation.")
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            } else {
                                Text("Repair task awaits a candidate report version.")
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            }
                            ForEach(cycle.retrievalExpansions) { expansion in
                                Label(
                                    "\(expansion.strategy.displayName) · \(expansion.outcome.displayName)",
                                    systemImage: expansion.outcome == .packet
                                        ? "checkmark.circle"
                                        : "minus.circle"
                                )
                                .font(.caption)
                                .foregroundStyle(.secondary)
                            }
                        }
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .accessibilityIdentifier(ResearchAccessibility.repairHistory)
            }
        }
    }

    @ViewBuilder
    private func scopedRepairEditor(_ detail: ResearchWorkflowDetail) -> some View {
        if let cycle = store.pendingRepairCycle, !store.repairSections.isEmpty {
            GroupBox("Scoped Repair") {
                VStack(alignment: .leading, spacing: 12) {
                    Text(
                        "Only the affected sections below can change. RSI Atlas preserves frozen sections, assertion and citation bindings, and authoritative calculation scope on the server."
                    )
                    .font(.caption)
                    .foregroundStyle(.secondary)

                    ForEach(store.repairSections) { section in
                        VStack(alignment: .leading, spacing: 6) {
                            Text(
                                section.sectionID.replacingOccurrences(of: "_", with: " ")
                                    .capitalized
                            )
                            .font(.caption.weight(.semibold))
                            if store.repairRequiresRetrieval {
                                Text(section.title)
                                    .font(.headline)
                                Text(section.prose)
                                    .textSelection(.enabled)
                                Text(
                                    "This section will be regenerated from the authorized evidence packet; its current text is shown for comparison."
                                )
                                .font(.caption)
                                .foregroundStyle(.secondary)
                            } else {
                                TextField(
                                    "Section title",
                                    text: Binding(
                                        get: {
                                            store.repairTitles[section.sectionID] ?? section.title
                                        },
                                        set: {
                                            store.updateRepairTitle(
                                                sectionID: section.sectionID,
                                                value: $0
                                            )
                                        }
                                    )
                                )
                                .accessibilityIdentifier(
                                    "research.report.repair-title.\(section.sectionID)"
                                )
                                TextEditor(
                                    text: Binding(
                                        get: {
                                            store.repairProse[section.sectionID] ?? section.prose
                                        },
                                        set: {
                                            store.updateRepairProse(
                                                sectionID: section.sectionID,
                                                value: $0
                                            )
                                        }
                                    )
                                )
                                .frame(minHeight: 100)
                                .accessibilityIdentifier(
                                    "research.report.repair-prose.\(section.sectionID)"
                                )
                            }
                        }
                    }

                    if store.repairRequiresRetrieval {
                        Divider()
                        if let expansion = store.repairPacketExpansion {
                            Label(
                                "Frozen evidence packet ready via \(expansion.strategy.displayName.lowercased()).",
                                systemImage: "checkmark.shield"
                            )
                            .font(.caption)
                        } else {
                            TextField(
                                "Targeted evidence query",
                                text: Binding(
                                    get: { store.repairQueryText },
                                    set: { store.updateRepairQueryText($0) }
                                ),
                                axis: .vertical
                            )
                            .lineLimit(2...4)
                            .accessibilityIdentifier(ResearchAccessibility.repairQuery)
                            Button("Run Evidence Search") {
                                Task { await store.expandRepairEvidence() }
                            }
                            .disabled(!store.canExpandRepairEvidence)
                            .accessibilityIdentifier(ResearchAccessibility.repairExpand)
                            if !cycle.retrievalExpansions.isEmpty {
                                Text(
                                    "\(cycle.retrievalExpansions.count) of 4 evidence query variants used. Abstentions do not authorize submission."
                                )
                                .font(.caption)
                                .foregroundStyle(.secondary)
                            }
                        }
                    }

                    Button(store.repairRequiresRetrieval ? "Regenerate & Submit" : "Submit Repair") {
                        Task { await store.submitRepair() }
                    }
                    .disabled(!store.canSubmitRepair)
                    .accessibilityIdentifier(ResearchAccessibility.repairSubmit)
                    Text(
                        store.repairRequiresRetrieval
                            ? "Regeneration replaces only the affected sections and their assertion/citation lineage from the exact frozen packet. Frozen sections remain unchanged, then every validator reruns before review."
                            : "Submission creates a new immutable report version and reruns numerical, citation, and sentence-lineage validation before review."
                    )
                    .font(.caption)
                    .foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .accessibilityIdentifier(ResearchAccessibility.repairEditor)
            }
        }
    }

    @ViewBuilder
    private func workflowIssues(_ detail: ResearchWorkflowDetail) -> some View {
        if !detail.issues.isEmpty {
            GroupBox("Citation Issues") {
                VStack(alignment: .leading, spacing: 8) {
                    ForEach(detail.issues) { issue in
                        Label(
                            ResearchCanvasCopy.issueLabel(issue.code),
                            systemImage: "exclamationmark.triangle.fill"
                        )
                        .foregroundStyle(.orange)
                        if !issue.detail.isEmpty {
                            Text(issue.detail)
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
    }

    @ViewBuilder
    private func reportAssertions(_ detail: ResearchWorkflowDetail) -> some View {
        if let report = detail.report {
            GroupBox("Assertions & Citations") {
                VStack(alignment: .leading, spacing: 12) {
                    ForEach(report.assertions) { assertion in
                        VStack(alignment: .leading, spacing: 5) {
                            Text(assertion.statement)
                            Text(
                                "Confidence \(assertion.confidence.formatted(.percent.precision(.fractionLength(0))))"
                            )
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            ForEach(
                                detail.citations.filter {
                                $0.assertionID == assertion.assertionID
                                }
                            ) { citation in
                                Button {
                                    store.selectCitation(citation)
                                } label: {
                                    Label(
                                        citation.pageNumbers.isEmpty
                                            ? "Open citation"
                                            : "Open citation · page \(citation.pageNumbers.map(String.init).joined(separator: ", "))",
                                        systemImage: "quote.opening"
                                    )
                                }
                                .buttonStyle(.link)
                                .accessibilityIdentifier(
                                    "research.citation.\(citation.citationID)"
                                )
                            }
                        }
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
    }

    @ViewBuilder
    private var citationInspector: some View {
        if let citation = store.selectedCitation {
            GroupBox("Selected Citation") {
                VStack(alignment: .leading, spacing: 8) {
                    Text(citation.textPreview)
                        .textSelection(.enabled)
                    if !citation.pageNumbers.isEmpty {
                        LabeledContent(
                            "Pages",
                            value: citation.pageNumbers.map(String.init).joined(separator: ", ")
                        )
                    }
                    HStack {
                        Button("Open Chunks", action: onOpenChunks)
                        Button("Copy Citation") {
                            NSPasteboard.general.clearContents()
                            NSPasteboard.general.setString(
                                "\(citation.locator)\n\(citation.textPreview)",
                                forType: .string
                            )
                        }
                    }
                    .controlSize(.small)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
    }

    @ViewBuilder
    private func reviewControls(_ detail: ResearchWorkflowDetail) -> some View {
        if detail.checkpoint.step == .awaitingHuman {
            GroupBox("Analyst Review") {
                VStack(alignment: .leading, spacing: 10) {
                    TextField(
                        "Required rationale",
                        text: Binding(
                            get: { store.rationale },
                            set: { store.updateRationale($0) }
                        ),
                        axis: .vertical
                    )
                    .lineLimit(2 ... 5)
                    .accessibilityIdentifier(ResearchAccessibility.rationale)

                    HStack {
                        Button("Approve") {
                            Task { await store.decide(.approve) }
                        }
                        .disabled(!store.canDecide || !detail.issues.isEmpty)
                        .accessibilityIdentifier(ResearchAccessibility.approve)

                        Button("Reject", role: .destructive) {
                            Task { await store.decide(.reject) }
                        }
                        .disabled(!store.canDecide)
                        .accessibilityIdentifier(ResearchAccessibility.reject)
                    }
                    Text(
                        "Approval requires complete citation lineage. Rejection remains available when evidence is unresolved."
                    )
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
        } else if detail.checkpoint.step == .repairReviewRequired {
            GroupBox("Failed Repair Review") {
                VStack(alignment: .leading, spacing: 10) {
                    Text(
                        "The second bounded repair still failed deterministic validation. This candidate cannot be approved."
                    )
                        .font(.callout)
                        .foregroundStyle(.secondary)
                    TextField(
                        "Required disposition rationale",
                        text: Binding(
                            get: { store.rationale },
                            set: { store.updateRationale($0) }
                        ),
                        axis: .vertical
                    )
                    .lineLimit(2 ... 5)
                    .accessibilityIdentifier(ResearchAccessibility.rationale)

                    HStack {
                        Button("Mark Unresolved", role: .destructive) {
                            Task { await store.decide(.markUnresolved) }
                        }
                        .disabled(!store.canDecide)
                        .accessibilityIdentifier(ResearchAccessibility.markUnresolved)

                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
    }

    private func evidenceRow(_ document: ResearchEvidenceOption) -> some View {
        HStack(spacing: 8) {
            Image(
                systemName: store.selectedDocument?.id == document.id
                ? "checkmark.circle.fill"
                    : "doc.text"
            )
                .foregroundStyle(
                    store.selectedDocument?.id == document.id
                        ? Color.accentColor
                        : Color.secondary
                )
                .frame(width: 16)
            VStack(alignment: .leading, spacing: 2) {
                Text(document.title).lineLimit(1)
                Text(document.sourceFilename ?? "Published local evidence")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
            }
        }
        .contentShape(.rect)
    }

    private func chunkSetRow(_ chunkSet: ResearchChunkSetOption) -> some View {
        HStack(spacing: 8) {
            Image(
                systemName: store.selectedChunkSet?.id == chunkSet.id
                ? "checkmark.circle.fill"
                    : "square.stack.3d.up"
            )
                .foregroundStyle(
                    store.selectedChunkSet?.id == chunkSet.id
                        ? Color.accentColor
                        : Color.secondary
                )
                .frame(width: 16)
            VStack(alignment: .leading, spacing: 2) {
                Text(chunkSet.strategyID.replacingOccurrences(of: "_", with: " ").capitalized)
                Text("\(chunkSet.chunkCount) chunks")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
        }
        .contentShape(.rect)
    }

    private func paneHeader(_ title: String, systemImage: String) -> some View {
        Label(title, systemImage: systemImage)
            .font(.headline)
            .padding(.horizontal, 16)
            .frame(height: 48)
    }

    private var statusSymbol: String {
        switch store.phase {
        case .completed:
            "checkmark.seal.fill"
        case .awaitingReview, .repairReviewRequired, .interrupted:
            "person.crop.circle.badge.questionmark"
        case .abstained:
            "minus.circle.fill"
        case .contextUnavailable, .failedRecoverably:
            "exclamationmark.triangle.fill"
        default:
            "circle.fill"
        }
    }

    private var statusStyle: HierarchicalShapeStyle {
        switch store.phase {
        case .contextUnavailable, .failedRecoverably:
            .primary
        default:
            .secondary
        }
    }
}

extension ResearchWorkflowStep {
    fileprivate static let visibleStages: [ResearchWorkflowStep] = [
        .planned, .retrieved, .specialistDone, .drafted, .numericallyValidated,
        .citationsValidated, .lineageValidated, .awaitingHuman, .completed,
    ]

    fileprivate var displayName: String {
        switch self {
        case .planned: "Plan"
        case .retrieved: "Evidence"
        case .specialistDone: "Finding"
        case .drafted: "Report"
        case .numericallyValidated: "Validate"
        case .citationsValidated: "Sources"
        case .lineageValidated: "Support"
        case .awaitingHuman: "Review"
        case .repairReviewRequired: "Resolve"
        case .completed: "Done"
        case .aborted: "Stopped"
        }
    }

    fileprivate func hasReached(_ other: ResearchWorkflowStep) -> Bool {
        let normalizedCurrent = self == .repairReviewRequired ? .awaitingHuman : self
        guard let current = Self.visibleStages.firstIndex(of: normalizedCurrent),
              let candidate = Self.visibleStages.firstIndex(of: other)
        else { return self == other }
        return candidate <= current
    }
}

extension ResearchCoverageStatus {
    fileprivate var displayName: String {
        rawValue.replacingOccurrences(of: "_", with: " ").capitalized
    }
}

extension ResearchFindingCompletionStatus {
    fileprivate var displayName: String {
        rawValue.replacingOccurrences(of: "_", with: " ").capitalized
    }
}

extension ResearchReviewAction {
    fileprivate var displayName: String {
        rawValue.replacingOccurrences(of: "_", with: " ").capitalized
    }
}

extension ResearchRepairNextAction {
    fileprivate var displayName: String {
        switch self {
        case .startSecondRepair:
            "The first repair failed. One final automatic repair is allowed."
        case .reviewRepairedReport:
            "The repaired report passed revalidation and requires analyst review."
        case .reviewRepeatedFailure:
            "The second repair failed. Analyst review is required."
        }
    }
}

extension ResearchRepairRetrievalStrategy {
    fileprivate var displayName: String {
        rawValue.replacingOccurrences(of: "_", with: " ").capitalized
    }
}

extension ResearchRetrievalOutcome {
    fileprivate var displayName: String {
        switch self {
        case .packet: "Evidence packet"
        case .abstain: "Abstained"
        }
    }
}
