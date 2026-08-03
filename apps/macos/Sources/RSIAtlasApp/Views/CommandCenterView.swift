import RSIAtlasCore
import SwiftUI

enum RuntimePresentationCopy {
    static let statusSummary =
        "Local runtime health, integrity, privacy, and resource evidence. This is not production or release readiness."
    static let modelExecutionBoundary =
        "Production-qualified model execution remains disabled; development candidates do not close production acceptance."
}

struct CommandCenterView: View {
    @Bindable var store: CommandCenterStore
    @Bindable var overviewStore: WorkspaceOverviewStore

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            header
            Divider()
            statusContent
        }
        .task {
            if store.state == .idle || overviewStore.state == .idle {
                await reloadAll()
            }
        }
        .toolbar {
            ToolbarItem {
                Button {
                    Task { await reloadAll() }
                } label: {
                    Label("Refresh Command Center", systemImage: "arrow.clockwise")
                }
                .keyboardShortcut("r", modifiers: .command)
                .disabled(isRefreshing)
                .help("Refresh workspace evidence and local runtime status (⌘R)")
                .accessibilityIdentifier(RuntimeAccessibility.refresh)
            }
        }
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .firstTextBaseline) {
                Text("Command Center")
                    .font(.largeTitle.weight(.semibold))
                Spacer()
                if let status = currentStatus {
                    Label(status.profile.displayName, systemImage: status.profile.systemImage)
                        .font(.callout.weight(.medium))
                        .foregroundStyle(.secondary)
                        .accessibilityIdentifier(RuntimeAccessibility.profile)
                } else {
                    Label("Local Runtime", systemImage: "desktopcomputer")
                        .font(.callout.weight(.medium))
                        .foregroundStyle(.secondary)
                        .accessibilityIdentifier(RuntimeAccessibility.profile)
                }
            }
            Text(RuntimePresentationCopy.statusSummary)
                .foregroundStyle(.secondary)
            Text(RuntimePresentationCopy.modelExecutionBoundary)
                .font(.callout)
                .foregroundStyle(.secondary)
        }
        .padding(24)
    }

    @ViewBuilder
    private var statusContent: some View {
        switch store.state {
        case .idle, .loading:
            ProgressView("Checking local runtime…")
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .accessibilityIdentifier(RuntimeAccessibility.loading)

        case let .loaded(status, isRefreshing, refreshFailure):
            List {
                workspaceActivitySections

                if let refreshFailure {
                    Section {
                        Label {
                            VStack(alignment: .leading, spacing: 4) {
                                Text("Showing the last successful check")
                                    .font(.body.weight(.medium))
                                Text(refreshFailure.message)
                                    .font(.callout)
                                    .foregroundStyle(.secondary)
                            }
                        } icon: {
                            Image(systemName: "clock.badge.exclamationmark")
                                .foregroundStyle(.orange)
                        }
                        .accessibilityIdentifier(RuntimeAccessibility.staleStatus)

                        Button("Retry Status Check") {
                            Task { await reloadAll() }
                        }
                        .accessibilityIdentifier(RuntimeAccessibility.retry)
                    }
                }

                Section {
                    HStack(alignment: .firstTextBaseline) {
                        Label(status.state.displayName, systemImage: status.state.systemImage)
                            .foregroundStyle(status.state.tint)
                            .accessibilityIdentifier(RuntimeAccessibility.overallState)
                        Spacer()
                        if isRefreshing {
                            ProgressView()
                                .controlSize(.small)
                                .accessibilityLabel("Refreshing runtime status")
                        }
                        Text(
                            "Checked \(status.checkedAt.formatted(date: .abbreviated, time: .standard))"
                        )
                        .foregroundStyle(.secondary)
                        .accessibilityIdentifier(RuntimeAccessibility.checkedAt)
                    }
                }

                ForEach(status.sections) { section in
                    Section {
                        ForEach(section.components) { component in
                            ComponentStatusRow(component: component)
                            if let remediation = component.remediation {
                                ComponentRemediationRow(
                                    componentID: component.componentID,
                                    remediation: remediation
                                )
                            }
                        }
                    } header: {
                        Text(section.title)
                            .textCase(nil)
                            .accessibilityIdentifier(RuntimeAccessibility.group(section.group))
                    }
                }
            }
            .listStyle(.inset)

        case let .failed(failure):
            ContentUnavailableView {
                Label(failure.title, systemImage: "exclamationmark.triangle")
            } description: {
                Text(failure.message)
                Text("Retry after restoring the local engine. No remote fallback will be used.")
            } actions: {
                Button("Retry") {
                    Task { await reloadAll() }
                }
                .keyboardShortcut(.defaultAction)
                .accessibilityIdentifier(RuntimeAccessibility.retry)
            }
            .accessibilityIdentifier(RuntimeAccessibility.errorState)
        }
    }

    private var currentStatus: SystemStatus? {
        guard case let .loaded(status, _, _) = store.state else { return nil }
        return status
    }

    private var isRefreshing: Bool {
        statusIsRefreshing || overviewIsRefreshing
    }

    private var statusIsRefreshing: Bool {
        switch store.state {
        case .loading:
            true
        case let .loaded(_, isRefreshing, _):
            isRefreshing
        case .idle, .failed:
            false
        }
    }

    private var overviewIsRefreshing: Bool {
        switch overviewStore.state {
        case .loading:
            true
        case let .loaded(_, isRefreshing, _):
            isRefreshing
        case .idle, .failed:
            false
        }
    }

    @ViewBuilder
    private var workspaceActivitySections: some View {
        switch overviewStore.state {
        case .idle, .loading:
            Section {
                ProgressView("Loading workspace evidence…")
                    .accessibilityIdentifier(WorkspaceActivityAccessibility.loading)
            } header: {
                workspaceActivityHeader
            }

        case let .failed(failure):
            Section {
                Label {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(failure.title)
                            .font(.body.weight(.medium))
                        Text(failure.message)
                            .font(.callout)
                            .foregroundStyle(.secondary)
                    }
                } icon: {
                    Image(systemName: "exclamationmark.triangle")
                        .foregroundStyle(.orange)
                }
                .accessibilityIdentifier(WorkspaceActivityAccessibility.failure)

                Button("Retry Workspace Evidence") {
                    Task { await overviewStore.reload() }
                }
                .accessibilityIdentifier(WorkspaceActivityAccessibility.retry)
            } header: {
                workspaceActivityHeader
            }

        case let .loaded(overview, isRefreshing, refreshFailure):
            Section {
                if let refreshFailure {
                    Label {
                        VStack(alignment: .leading, spacing: 4) {
                            Text("Showing the last successful workspace evidence")
                                .font(.body.weight(.medium))
                            Text(refreshFailure.message)
                                .font(.callout)
                                .foregroundStyle(.secondary)
                        }
                    } icon: {
                        Image(systemName: "clock.badge.exclamationmark")
                            .foregroundStyle(.orange)
                    }
                    .accessibilityIdentifier(WorkspaceActivityAccessibility.stale)
                }

                LazyVGrid(
                    columns: [GridItem(.adaptive(minimum: 190), spacing: 12)],
                    alignment: .leading,
                    spacing: 12
                ) {
                    ForEach(
                        WorkspaceOverviewCardPresentation.cards(for: overview),
                        id: \.accessibilityIdentifier
                    ) { card in
                        WorkspaceOverviewCard(presentation: card)
                    }
                }
                .padding(.vertical, 4)

                HStack {
                    Text(
                        "Generated \(overview.generatedAt.formatted(date: .abbreviated, time: .standard))"
                    )
                    .foregroundStyle(.secondary)
                    .accessibilityIdentifier(WorkspaceActivityAccessibility.generatedAt)
                    Spacer()
                    if isRefreshing {
                        ProgressView()
                            .controlSize(.small)
                            .accessibilityLabel("Refreshing workspace evidence")
                    }
                }
            } header: {
                workspaceActivityHeader
            }
        }
    }

    private var workspaceActivityHeader: some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(WorkspaceActivityPresentation.title)
                .font(.headline)
            Text(WorkspaceActivityPresentation.boundary)
                .font(.caption)
                .foregroundStyle(.secondary)
                .textCase(nil)
        }
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier(WorkspaceActivityAccessibility.section)
    }

    private func reloadAll() async {
        async let statusReload: Void = store.reload()
        async let overviewReload: Void = overviewStore.reload()
        _ = await (statusReload, overviewReload)
    }
}
