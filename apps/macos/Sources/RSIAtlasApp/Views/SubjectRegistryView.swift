import RSIAtlasCore
import SwiftUI

struct SubjectRegistryView: View {
    @Bindable var store: SubjectRegistryStore

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            header
            Divider()
            content
        }
        .task {
            if store.state == .idle {
                await store.reload()
            }
        }
        .toolbar {
            ToolbarItem {
                Button {
                    Task { await store.reload() }
                } label: {
                    Label("Refresh Protocols & Assets", systemImage: "arrow.clockwise")
                }
                .keyboardShortcut("r", modifiers: .command)
                .disabled(isRefreshing)
                .help("Refresh canonical subjects and evidenced relationships (⌘R)")
            }
        }
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Protocols & Assets")
                .font(.largeTitle.weight(.semibold))
            Text(
                "Canonical workspace subjects, identity evidence, and explicit relationships. Unconnected dossier authorities remain visibly unavailable."
            )
            .foregroundStyle(.secondary)
        }
        .padding(24)
    }

    @ViewBuilder
    private var content: some View {
        switch store.state {
        case .idle, .loading:
            ProgressView("Loading canonical subjects…")
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .accessibilityIdentifier(SubjectRegistryAccessibility.loading)

        case let .failed(failure):
            ContentUnavailableView {
                Label(failure.title, systemImage: "exclamationmark.triangle")
            } description: {
                Text(failure.message)
            } actions: {
                Button("Retry") { Task { await store.reload() } }
                    .keyboardShortcut(.defaultAction)
                    .accessibilityIdentifier(SubjectRegistryAccessibility.retry)
            }
            .accessibilityIdentifier(SubjectRegistryAccessibility.failure)

        case let .loaded(snapshot, _, refreshFailure):
            if snapshot.subjects.isEmpty {
                ContentUnavailableView {
                    Label("No canonical subjects", systemImage: "shippingbox")
                } description: {
                    Text("Register an evidenced subject before opening a protocol or asset dossier.")
                } actions: {
                    Button("Refresh") { Task { await store.reload() } }
                        .accessibilityIdentifier(SubjectRegistryAccessibility.retry)
                }
                .accessibilityIdentifier(SubjectRegistryAccessibility.empty)
            } else {
                HSplitView {
                    subjectList(snapshot)
                        .frame(minWidth: 230, idealWidth: 270, maxWidth: 340)
                    dossier(snapshot, refreshFailure: refreshFailure)
                        .frame(minWidth: 520, maxWidth: .infinity, maxHeight: .infinity)
                }
            }
        }
    }

    private func subjectList(_ snapshot: SubjectRegistrySnapshot) -> some View {
        List(
            selection: Binding(
                get: { snapshot.selectedSubjectID },
                set: { subjectID in
                    guard let subjectID else { return }
                    Task { await store.select(subjectID: subjectID) }
                }
            )
        ) {
            ForEach(snapshot.subjects) { subject in
                VStack(alignment: .leading, spacing: 3) {
                    Text(subject.canonicalName)
                        .font(.body.weight(.medium))
                    HStack(spacing: 6) {
                        Text(subject.subjectType.displayName)
                        Text("·")
                        Text(subject.resolutionDecision.displayName)
                    }
                    .font(.caption)
                    .foregroundStyle(.secondary)
                }
                .tag(subject.subjectID)
                .accessibilityLabel(
                    "\(subject.canonicalName), \(subject.subjectType.displayName), \(subject.resolutionDecision.displayName)"
                )
            }
        }
        .listStyle(.sidebar)
        .accessibilityIdentifier(SubjectRegistryAccessibility.list)
    }

    @ViewBuilder
    private func dossier(
        _ snapshot: SubjectRegistrySnapshot,
        refreshFailure: SubjectRegistryFailure?
    ) -> some View {
        if let subject = snapshot.selectedSubject {
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 18) {
                    if let refreshFailure {
                        Label {
                            VStack(alignment: .leading, spacing: 3) {
                                Text("Showing the last successful subject registry")
                                    .font(.body.weight(.medium))
                                Text(refreshFailure.message)
                                    .font(.callout)
                                    .foregroundStyle(.secondary)
                            }
                        } icon: {
                            Image(systemName: "clock.badge.exclamationmark")
                                .foregroundStyle(.orange)
                        }
                        .accessibilityIdentifier(SubjectRegistryAccessibility.stale)
                    }

                    subjectTitle(subject)
                    identityGroup(subject)
                    relationshipGroup(snapshot)

                    VStack(alignment: .leading, spacing: 4) {
                        Text("Dossier authorities")
                            .font(.title2.weight(.semibold))
                        Text(
                            "Availability is category-specific. Identity metadata is not promoted into research evidence."
                        )
                        .font(.callout)
                        .foregroundStyle(.secondary)
                    }

                    LazyVGrid(
                        columns: [GridItem(.adaptive(minimum: 320), spacing: 12)],
                        alignment: .leading,
                        spacing: 12
                    ) {
                        ForEach(
                            SubjectDynamicAuthorityPresentation.ordered(
                                alerts: snapshot.alerts,
                                research: snapshot.research,
                                market: snapshot.market,
                                chain: snapshot.chain,
                                governance: snapshot.governance,
                                development: snapshot.development,
                                tokenomics: snapshot.tokenomics,
                                security: snapshot.security,
                                treasury: snapshot.treasury,
                                claims: snapshot.claims,
                                contradictions: snapshot.contradictions
                            ),
                            id: \.self
                        ) { authority in
                            dynamicAuthorityCard(authority, snapshot: snapshot)
                        }
                    }

                    documentsCard(snapshot.documents)

                    LazyVGrid(
                        columns: [GridItem(.adaptive(minimum: 210), spacing: 12)],
                        alignment: .leading,
                        spacing: 12
                    ) {
                        ForEach(SubjectDossierCategoryPresentation.cards, id: \.accessibilityIdentifier) { card in
                            dossierCard(card)
                        }
                    }
                }
                .padding(24)
            }
            .accessibilityIdentifier(SubjectRegistryAccessibility.detail)
        } else {
            ContentUnavailableView("Choose a subject", systemImage: "shippingbox")
        }
    }

    private func subjectTitle(_ subject: SubjectRecord) -> some View {
        HStack(alignment: .firstTextBaseline) {
            VStack(alignment: .leading, spacing: 4) {
                Text(subject.canonicalName)
                    .font(.title.weight(.semibold))
                Text(subject.subjectType.displayName)
                    .foregroundStyle(.secondary)
            }
            Spacer()
            Label(subject.resolutionDecision.displayName, systemImage: "checkmark.seal")
                .foregroundStyle(.secondary)
        }
    }

    private func identityGroup(_ subject: SubjectRecord) -> some View {
        GroupBox("Canonical identity") {
            Grid(alignment: .leading, horizontalSpacing: 16, verticalSpacing: 10) {
                identityRow("Internal ID", subject.subjectID, monospaced: true)
                identityRow(
                    "Confidence",
                    subject.resolutionConfidence.formatted(.percent.precision(.fractionLength(0)))
                )
                identityRow(
                    "Aliases",
                    subject.aliases.isEmpty ? "None recorded" : subject.aliases.joined(separator: ", ")
                )
                identityRow(
                    "External IDs",
                    subject.externalIdentifiers.isEmpty
                        ? "None recorded"
                        : subject.externalIdentifiers
                            .map { "\($0.namespace):\($0.value)" }
                            .joined(separator: ", ")
                )
                identityRow(
                    "Chain IDs",
                    subject.chainIdentifiers.isEmpty
                        ? "None recorded"
                        : subject.chainIdentifiers
                            .map { "\($0.family.rawValue)/\($0.network): \($0.identifier)" }
                            .joined(separator: "\n"),
                    monospaced: !subject.chainIdentifiers.isEmpty
                )
                identityRow(
                    "Recorded",
                    subject.recordedAt.formatted(date: .abbreviated, time: .standard)
                )
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.top, 6)
        }
    }

    private func identityRow(
        _ label: String,
        _ value: String,
        monospaced: Bool = false
    ) -> some View {
        GridRow {
            Text(label)
                .foregroundStyle(.secondary)
                .gridColumnAlignment(.trailing)
            Text(value)
                .font(monospaced ? .caption.monospaced() : .body)
                .textSelection(.enabled)
        }
    }

    private func relationshipGroup(_ snapshot: SubjectRegistrySnapshot) -> some View {
        GroupBox {
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    Label("Evidenced relationships", systemImage: "point.3.connected.trianglepath.dotted")
                        .font(.headline)
                    Spacer()
                    Text(SubjectRelationshipPresentation.value(for: snapshot.relationships))
                        .foregroundStyle(.secondary)
                }
                switch snapshot.relationships {
                case .empty:
                    Text("No relationships are recorded for this subject.")
                        .foregroundStyle(.secondary)
                case .unavailable:
                    Text("Relationship authority could not be loaded. No empty-state inference was made.")
                        .foregroundStyle(.secondary)
                case let .available(relationships):
                    ForEach(relationships) { relationship in
                        Divider()
                        HStack {
                            Text(
                                SubjectRelationshipPresentation.directionLabel(
                                    type: relationship.relationshipType,
                                    selectedIsSource: relationship.sourceSubjectID
                                        == snapshot.selectedSubjectID
                                )
                            )
                                .font(.body.weight(.medium))
                            Spacer()
                            Text(relatedName(relationship, in: snapshot))
                                .foregroundStyle(.secondary)
                            Text(
                                relationship.resolutionConfidence.formatted(
                                    .percent.precision(.fractionLength(0))
                                )
                            )
                            .foregroundStyle(.secondary)
                        }
                    }
                }
            }
            .padding(.vertical, 4)
        }
        .accessibilityIdentifier(SubjectRegistryAccessibility.relationships)
    }

    private func relatedName(
        _ relationship: SubjectRelationship,
        in snapshot: SubjectRegistrySnapshot
    ) -> String {
        let relatedID = relationship.sourceSubjectID == snapshot.selectedSubjectID
            ? relationship.targetSubjectID
            : relationship.sourceSubjectID
        return snapshot.subjects.first(where: { $0.subjectID == relatedID })?.canonicalName
            ?? relatedID
    }

    private func dossierCard(_ card: SubjectDossierCategoryPresentation) -> some View {
        GroupBox {
            VStack(alignment: .leading, spacing: 7) {
                Label(card.title, systemImage: card.systemImage)
                    .font(.headline)
                Text(card.value)
                    .font(.title3.weight(.semibold))
                Text(card.detail)
                    .font(.callout)
                    .foregroundStyle(.secondary)
            }
            .frame(maxWidth: .infinity, minHeight: 112, alignment: .topLeading)
        }
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier(card.accessibilityIdentifier)
    }

    @ViewBuilder
    private func dynamicAuthorityCard(
        _ authority: SubjectDynamicAuthorityPresentation,
        snapshot: SubjectRegistrySnapshot
    ) -> some View {
        switch authority {
        case .alerts:
            alertsCard(snapshot.alerts)
        case .research:
            researchCard(snapshot.research)
        case .market:
            marketCard(snapshot.market)
        case .chain:
            chainCard(snapshot.chain)
        case .governance:
            governanceCard(snapshot.governance)
        case .development:
            developmentCard(snapshot.development)
        case .tokenomics:
            specialistCard(snapshot.tokenomics, type: .tokenomics, systemImage: "chart.pie")
        case .security:
            specialistCard(snapshot.security, type: .security, systemImage: "lock.shield")
        case .treasury:
            specialistCard(snapshot.treasury, type: .treasury, systemImage: "building.columns")
        case .claims:
            claimsCard(snapshot.claims)
        case .contradictions:
            contradictionsCard(snapshot.contradictions)
        }
    }

    private func documentsCard(_ evidence: SubjectDocumentEvidence) -> some View {
        GroupBox {
            VStack(alignment: .leading, spacing: 7) {
                Label("Documents", systemImage: "doc.text.magnifyingglass")
                    .font(.headline)
                Text(SubjectDocumentPresentation.value(for: evidence))
                    .font(.title3.weight(.semibold))
                Text(SubjectDocumentPresentation.detail(for: evidence))
                    .font(.callout)
                    .foregroundStyle(.secondary)
                if case let .available(documents) = evidence {
                    ForEach(documents) { document in
                        Divider()
                        VStack(alignment: .leading, spacing: 3) {
                            Text(document.title)
                                .font(.body.weight(.medium))
                            Text(
                                "\(document.role.displayName) · \(document.chunkCount) chunks · \(document.resolutionConfidence.formatted(.percent.precision(.fractionLength(0))))"
                            )
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            Text(document.documentVersionID)
                                .font(.caption2.monospaced())
                                .foregroundStyle(.secondary)
                                .textSelection(.enabled)
                        }
                    }
                }
            }
            .frame(maxWidth: .infinity, minHeight: 112, alignment: .topLeading)
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("subjects.category.documents")
    }

    private func alertsCard(_ evidence: SubjectAlertEvidence) -> some View {
        GroupBox {
            VStack(alignment: .leading, spacing: 7) {
                Label("Alerts", systemImage: "bell")
                    .font(.headline)
                Text(SubjectAlertPresentation.value(for: evidence))
                    .font(.title3.weight(.semibold))
                Text(SubjectAlertPresentation.detail(for: evidence))
                    .font(.callout)
                    .foregroundStyle(.secondary)
                if case let .available(alerts) = evidence {
                    ForEach(alerts) { alert in
                        Divider()
                        VStack(alignment: .leading, spacing: 3) {
                            Text(alert.changeSummary)
                                .font(.body.weight(.medium))
                            Text(
                                "\(alert.severity.displayName) · \(alert.status.displayName) · \(alert.detectedAt.formatted(date: .abbreviated, time: .shortened))"
                            )
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            Text("\(alert.sourceSubjectID) · \(alert.ruleID)")
                                .font(.caption2.monospaced())
                                .foregroundStyle(.secondary)
                                .textSelection(.enabled)
                        }
                    }
                }
            }
            .frame(maxWidth: .infinity, minHeight: 112, alignment: .topLeading)
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("subjects.category.alerts")
    }

    private func researchCard(_ evidence: SubjectResearchEvidence) -> some View {
        GroupBox {
            VStack(alignment: .leading, spacing: 7) {
                Label("Research", systemImage: "text.book.closed")
                    .font(.headline)
                Text(SubjectResearchPresentation.value(for: evidence))
                    .font(.title3.weight(.semibold))
                Text(SubjectResearchPresentation.detail(for: evidence))
                    .font(.callout)
                    .foregroundStyle(.secondary)
                if case let .available(records) = evidence {
                    ForEach(records) { record in
                        Divider()
                        VStack(alignment: .leading, spacing: 3) {
                            Text(record.title)
                                .font(.body.weight(.medium))
                            Text(
                                "\(SubjectResearchPresentation.step(record.step)) · \(record.updatedAt.formatted(date: .abbreviated, time: .shortened))"
                            )
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            if let reportID = record.reportID {
                                Text(reportID)
                                    .font(.caption2.monospaced())
                                    .foregroundStyle(.secondary)
                                    .textSelection(.enabled)
                            }
                        }
                    }
                }
            }
            .frame(maxWidth: .infinity, minHeight: 112, alignment: .topLeading)
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("subjects.category.research")
    }

    private func marketCard(_ evidence: SubjectMarketEvidence) -> some View {
        GroupBox {
            VStack(alignment: .leading, spacing: 7) {
                Label("Market", systemImage: "chart.xyaxis.line")
                    .font(.headline)
                Text(SubjectMarketPresentation.value(for: evidence))
                    .font(.title3.weight(.semibold))
                Text(SubjectMarketPresentation.detail(for: evidence))
                    .font(.callout)
                    .foregroundStyle(.secondary)
                if case let .available(records) = evidence {
                    ForEach(records) { record in
                        Divider()
                        VStack(alignment: .leading, spacing: 3) {
                            Text("\(record.venueSymbol) · \(record.venue)")
                                .font(.body.weight(.medium))
                            Text("Last \(record.last) \(record.quote)")
                                .font(.callout.monospacedDigit())
                            Text(
                                "Bid \(record.bid) · Ask \(record.ask) · \(record.quality.displayName) · \(record.providerQuality.displayName)"
                            )
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            Text(record.sourceSubjectID)
                                .font(.caption2.monospaced())
                                .foregroundStyle(.secondary)
                                .textSelection(.enabled)
                        }
                    }
                }
            }
            .frame(maxWidth: .infinity, minHeight: 112, alignment: .topLeading)
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("subjects.category.market")
    }

    private func chainCard(_ evidence: SubjectChainEvidence) -> some View {
        GroupBox {
            VStack(alignment: .leading, spacing: 7) {
                Label("Chain", systemImage: "link")
                    .font(.headline)
                Text(SubjectChainPresentation.value(for: evidence))
                    .font(.title3.weight(.semibold))
                Text(SubjectChainPresentation.detail(for: evidence))
                    .font(.callout)
                    .foregroundStyle(.secondary)
                if case let .available(records) = evidence {
                    ForEach(records) { record in
                        Divider()
                        VStack(alignment: .leading, spacing: 3) {
                            Text(
                                "\(record.sourceFamily.rawValue.capitalized) · \(record.network) · #\(record.height)"
                            )
                            .font(.body.weight(.medium))
                            Text(
                                "\(record.transactionCount) transactions · \(record.measurementName.displayName) \(record.measurementValue)"
                            )
                            .font(.callout.monospacedDigit())
                            Text(
                                [
                                    record.quality.displayName,
                                    record.finality?.displayName,
                                    record.providerQuality.displayName,
                                ].compactMap { $0 }.joined(separator: " · ")
                            )
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            Text("\(record.sourceSubjectID) · \(record.blockReference)")
                                .font(.caption2.monospaced())
                                .foregroundStyle(.secondary)
                                .lineLimit(2)
                                .textSelection(.enabled)
                        }
                    }
                }
            }
            .frame(maxWidth: .infinity, minHeight: 112, alignment: .topLeading)
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("subjects.category.chain")
    }

    private func governanceCard(_ evidence: SubjectGovernanceEvidence) -> some View {
        GroupBox {
            VStack(alignment: .leading, spacing: 7) {
                Label("Governance", systemImage: "person.3.sequence")
                    .font(.headline)
                Text(SubjectGovernancePresentation.value(for: evidence))
                    .font(.title3.weight(.semibold))
                Text(SubjectGovernancePresentation.detail(for: evidence))
                    .font(.callout)
                    .foregroundStyle(.secondary)
                if case let .available(records) = evidence {
                    ForEach(records) { record in
                        Divider()
                        VStack(alignment: .leading, spacing: 3) {
                            Text("\(record.proposalID) · \(record.status.displayName)")
                                .font(.body.weight(.medium))
                            Text(
                                "\(record.quorumReached ? "Quorum reached" : "Quorum not reached") · \(Double(record.participationBPS) / 100, format: .number.precision(.fractionLength(2)))% participation"
                            )
                            .font(.callout.monospacedDigit())
                            Text(
                                "\(record.quality.displayName) · \(record.providerQuality.displayName) · \(record.eventTime.formatted(date: .abbreviated, time: .shortened))"
                            )
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            if let executionID = record.onChainExecutionID {
                                Text("Execution \(executionID)")
                                    .font(.caption2.monospaced())
                                    .foregroundStyle(.secondary)
                                    .lineLimit(2)
                                    .textSelection(.enabled)
                            }
                            Text(record.sourceSubjectID)
                                .font(.caption2.monospaced())
                                .foregroundStyle(.secondary)
                                .textSelection(.enabled)
                        }
                    }
                }
            }
            .frame(maxWidth: .infinity, minHeight: 112, alignment: .topLeading)
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("subjects.category.governance")
    }

    private func developmentCard(_ evidence: SubjectDevelopmentEvidence) -> some View {
        GroupBox {
            VStack(alignment: .leading, spacing: 7) {
                Label("Development", systemImage: "hammer")
                    .font(.headline)
                Text(SubjectDevelopmentPresentation.value(for: evidence))
                    .font(.title3.weight(.semibold))
                Text(SubjectDevelopmentPresentation.detail(for: evidence))
                    .font(.callout)
                    .foregroundStyle(.secondary)
                if case let .available(records) = evidence {
                    ForEach(records) { record in
                        Divider()
                        VStack(alignment: .leading, spacing: 3) {
                            Text("\(record.repository) · \(record.eventType.displayName)")
                                .font(.body.weight(.medium))
                            Text(record.ref)
                                .font(.callout.monospaced())
                            Text(
                                "\(record.isBot ? "Bot-authored" : "Human-authored") · \(record.quality.displayName) · \(record.providerQuality.displayName)"
                            )
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            Text(
                                "\(record.eventTime.formatted(date: .abbreviated, time: .shortened)) · rate limit \(record.rateLimitRemaining)"
                            )
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            Text("\(record.sourceSubjectID) · \(record.cursor)")
                                .font(.caption2.monospaced())
                                .foregroundStyle(.secondary)
                                .lineLimit(2)
                                .textSelection(.enabled)
                        }
                    }
                }
            }
            .frame(maxWidth: .infinity, minHeight: 112, alignment: .topLeading)
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("subjects.category.development")
    }

    private func specialistCard(
        _ evidence: SubjectSpecialistEvidence,
        type: SubjectSpecialistType,
        systemImage: String
    ) -> some View {
        GroupBox {
            VStack(alignment: .leading, spacing: 7) {
                Label(type.displayName, systemImage: systemImage)
                    .font(.headline)
                Text(SubjectSpecialistPresentation.value(for: evidence, type: type))
                    .font(.title3.weight(.semibold))
                Text(SubjectSpecialistPresentation.detail(for: evidence, type: type))
                    .font(.callout)
                    .foregroundStyle(.secondary)
                if case let .available(records) = evidence {
                    ForEach(records) { record in
                        Divider()
                        VStack(alignment: .leading, spacing: 3) {
                            Text(record.answer)
                                .font(.body.weight(.medium))
                            Text(
                                "\(record.completionStatus.rawValue.replacingOccurrences(of: "_", with: " ").capitalized) · \(record.confidence.formatted(.percent.precision(.fractionLength(0)))) confidence"
                            )
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            Text(
                                "\(record.supportingChunkIDs.count) supporting · \(record.contradictoryChunkIDs.count) contradictory · \(record.missingEvidence.count) missing"
                            )
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            if let reviewAction = record.reviewAction {
                                Text("Review: \(reviewAction.displayName)")
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            }
                            Text("\(record.findingID) · \(record.reportID) · v\(record.reportVersion)")
                                .font(.caption2.monospaced())
                                .foregroundStyle(.secondary)
                                .lineLimit(2)
                                .textSelection(.enabled)
                        }
                    }
                }
            }
            .frame(maxWidth: .infinity, minHeight: 112, alignment: .topLeading)
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("subjects.category.\(type.rawValue)")
    }

    private func claimsCard(_ evidence: SubjectClaimEvidence) -> some View {
        GroupBox {
            VStack(alignment: .leading, spacing: 7) {
                Label("Claims", systemImage: "quote.bubble")
                    .font(.headline)
                Text(SubjectClaimPresentation.value(for: evidence))
                    .font(.title3.weight(.semibold))
                Text(SubjectClaimPresentation.detail(for: evidence))
                    .font(.callout)
                    .foregroundStyle(.secondary)
                if case let .available(records) = evidence {
                    ForEach(records) { record in
                        Divider()
                        VStack(alignment: .leading, spacing: 3) {
                            Text(record.statement)
                                .font(.body.weight(.medium))
                            Text(
                                "\(record.isInterpretation ? "Interpretation" : "Factual assertion") · \(record.confidence.formatted(.percent.precision(.fractionLength(0)))) confidence"
                            )
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            Text(
                                "\(record.supportingChunkIDs.count) supporting chunks · \(record.contradictoryChunkIDs.count) contradictory chunks"
                            )
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            Text(SubjectClaimPresentation.state(for: record))
                                .font(.caption)
                                .foregroundStyle(.secondary)
                            Text("\(record.assertionID) · \(record.reportID) · v\(record.reportVersion)")
                                .font(.caption2.monospaced())
                                .foregroundStyle(.secondary)
                                .lineLimit(2)
                                .textSelection(.enabled)
                        }
                    }
                }
            }
            .frame(maxWidth: .infinity, minHeight: 112, alignment: .topLeading)
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("subjects.category.claims")
    }

    private func contradictionsCard(_ evidence: SubjectContradictionEvidence) -> some View {
        GroupBox {
            VStack(alignment: .leading, spacing: 7) {
                Label("Contradictions", systemImage: "arrow.left.arrow.right")
                    .font(.headline)
                Text(SubjectContradictionPresentation.value(for: evidence))
                    .font(.title3.weight(.semibold))
                Text(SubjectContradictionPresentation.detail(for: evidence))
                    .font(.callout)
                    .foregroundStyle(.secondary)
                if case let .available(records) = evidence {
                    ForEach(records) { record in
                        Divider()
                        VStack(alignment: .leading, spacing: 3) {
                            Text(record.statement)
                                .font(.body.weight(.medium))
                            Text(
                                "\(record.contradictoryChunkIDs.count) contradictory chunks · \(record.contradictionCitationIDs.count) contradiction citations"
                            )
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            Text(SubjectContradictionPresentation.state(for: record))
                                .font(.caption)
                                .foregroundStyle(.secondary)
                            Text("\(record.assertionID) · \(record.reportID) · v\(record.reportVersion)")
                                .font(.caption2.monospaced())
                                .foregroundStyle(.secondary)
                                .lineLimit(2)
                                .textSelection(.enabled)
                        }
                    }
                }
            }
            .frame(maxWidth: .infinity, minHeight: 112, alignment: .topLeading)
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("subjects.category.contradictions")
    }

    private var isRefreshing: Bool {
        switch store.state {
        case .loading: true
        case let .loaded(_, isRefreshing, _): isRefreshing
        case .idle, .failed: false
        }
    }
}
