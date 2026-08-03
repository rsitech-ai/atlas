import Foundation
import RSIAtlasCore

enum WorkspaceActivityAccessibility {
    static let section = "workspace_activity.section"
    static let loading = "workspace_activity.loading"
    static let failure = "workspace_activity.failure"
    static let retry = "workspace_activity.retry"
    static let stale = "workspace_activity.stale"
    static let generatedAt = "workspace_activity.generated_at"
}

enum WorkspaceActivityPresentation {
    static let title = "Workspace Activity"
    static let boundary =
        "Recent workspace evidence, bounded to 200 records per category. Counts are not lifetime totals."

    static func countLabel(visibleCount: Int, hasMore: Bool) -> String {
        if visibleCount == 0 { return "No recent records" }
        return hasMore ? "\(visibleCount)+ recent" : "\(visibleCount) recent"
    }
}

enum WorkspaceOverviewCardEmphasis: Equatable {
    case standard
    case warning
    case critical
    case unavailable
}

struct WorkspaceOverviewCardPresentation: Equatable {
    let title: String
    let value: String
    let detail: String
    let systemImage: String
    let emphasis: WorkspaceOverviewCardEmphasis
    let latestEvidenceAt: Date?
    let accessibilityIdentifier: String

    var accessibilityLabel: String {
        let summary = "\(title). \(value). \(detail)"
        guard let latestEvidenceAt else { return summary }
        return "\(summary). Latest evidence \(latestEvidenceAt.formatted(date: .abbreviated, time: .standard))"
    }

    static func cards(for overview: CommandCenterOverview) -> [Self] {
        [
            workflowCard(overview.workflows),
            sourceCard(overview.sources),
            alertCard(overview.alerts),
            regressionCard(overview.regressions),
        ]
    }

    private static func workflowCard(_ overview: WorkflowOverview) -> Self {
        Self(
            title: "Research workflows",
            value: WorkspaceActivityPresentation.countLabel(
                visibleCount: overview.visibleCount,
                hasMore: overview.hasMore
            ),
            detail: "\(overview.inProgress) in progress · \(overview.awaitingReview) awaiting review · \(overview.completed) completed · \(overview.failed) failed",
            systemImage: "point.3.connected.trianglepath.dotted",
            emphasis: overview.failed > 0 ? .warning : .standard,
            latestEvidenceAt: overview.latestUpdatedAt,
            accessibilityIdentifier: "workspace_activity.workflows"
        )
    }

    private static func sourceCard(_ overview: SourceOverview) -> Self {
        Self(
            title: "Sources",
            value: WorkspaceActivityPresentation.countLabel(
                visibleCount: overview.visibleCount,
                hasMore: overview.hasMore
            ),
            detail: "\(overview.healthy) healthy · \(overview.degraded) degraded · \(overview.stale) stale · \(overview.unavailable) unavailable",
            systemImage: "tray.full",
            emphasis: overview.stale + overview.unavailable > 0 ? .warning : .standard,
            latestEvidenceAt: overview.latestCollectedAt,
            accessibilityIdentifier: "workspace_activity.sources"
        )
    }

    private static func alertCard(_ overview: AlertOverview) -> Self {
        Self(
            title: "Monitoring alerts",
            value: WorkspaceActivityPresentation.countLabel(
                visibleCount: overview.visibleCount,
                hasMore: overview.hasMore
            ),
            detail: "\(overview.open) open · \(overview.resolved) resolved · \(overview.criticalOpen) critical · \(overview.awaitingReview) awaiting review",
            systemImage: "bell.badge",
            emphasis: overview.criticalOpen > 0 ? .critical : (overview.open > 0 ? .warning : .standard),
            latestEvidenceAt: overview.latestDetectedAt,
            accessibilityIdentifier: "workspace_activity.alerts"
        )
    }

    private static func regressionCard(_ overview: RegressionOverview) -> Self {
        let value: String
        let emphasis: WorkspaceOverviewCardEmphasis
        switch overview.state {
        case .unavailable:
            value = "Unavailable"
            emphasis = .unavailable
        case .developmentOnly:
            value = "Development only"
            emphasis = .warning
        case .available:
            value = overview.failingChecks == 0 ? "Passing" : "Failures present"
            emphasis = overview.failingChecks == 0 ? .standard : .critical
        case .empty:
            value = "Unavailable"
            emphasis = .unavailable
        }
        return Self(
            title: "Regression checks",
            value: value,
            detail: overview.summary,
            systemImage: "checkmark.seal",
            emphasis: emphasis,
            latestEvidenceAt: overview.latestCompletedAt,
            accessibilityIdentifier: "workspace_activity.regressions"
        )
    }
}
