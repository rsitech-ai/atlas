import Foundation
import Testing

@testable import RSIAtlasApp
@testable import RSIAtlasCore

struct WorkspaceOverviewPresentationTests {
    @Test
    func countCopyNeverMisrepresentsBoundedEvidenceAsATotal() {
        #expect(WorkspaceActivityPresentation.countLabel(visibleCount: 0, hasMore: false) == "No recent records")
        #expect(WorkspaceActivityPresentation.countLabel(visibleCount: 17, hasMore: false) == "17 recent")
        #expect(WorkspaceActivityPresentation.countLabel(visibleCount: 200, hasMore: true) == "200+ recent")
    }

    @Test
    func overviewCardsExposeCompleteStableAccessibilitySemantics() throws {
        let overview = try appFixtureOverview()
        let cards = WorkspaceOverviewCardPresentation.cards(for: overview)

        #expect(cards.map(\.accessibilityIdentifier) == [
            "workspace_activity.workflows",
            "workspace_activity.sources",
            "workspace_activity.alerts",
            "workspace_activity.regressions",
        ])
        #expect(cards[0].accessibilityLabel.contains("5 recent"))
        #expect(cards[0].accessibilityLabel.contains("2 awaiting review"))
        #expect(cards[0].accessibilityLabel.contains("Latest evidence"))
        #expect(cards[1].accessibilityLabel.contains("1 unavailable"))
        #expect(cards[2].accessibilityLabel.contains("1 critical"))
        #expect(cards[3].value == "Unavailable")
        #expect(cards[3].accessibilityLabel.contains("No durable production regression authority"))
    }

    @Test
    func workspaceActivityIdentifiersCoverLoadingFailureStaleAndTimestampStates() {
        #expect(WorkspaceActivityAccessibility.section == "workspace_activity.section")
        #expect(WorkspaceActivityAccessibility.loading == "workspace_activity.loading")
        #expect(WorkspaceActivityAccessibility.failure == "workspace_activity.failure")
        #expect(WorkspaceActivityAccessibility.retry == "workspace_activity.retry")
        #expect(WorkspaceActivityAccessibility.stale == "workspace_activity.stale")
        #expect(WorkspaceActivityAccessibility.generatedAt == "workspace_activity.generated_at")
    }
}

private func appFixtureOverview() throws -> CommandCenterOverview {
    let json = """
    {
      "schema_version":"1.0.0",
      "context":{"tenant_id":"11111111-1111-4111-8111-111111111111","workspace_id":"22222222-2222-4222-8222-222222222222","actor_id":"33333333-3333-4333-8333-333333333333","trace_id":"44444444-4444-4444-8444-444444444444"},
      "generated_at":"2026-08-03T16:00:00Z",
      "workflows":{"state":"available","visible_count":5,"has_more":false,"in_progress":1,"awaiting_review":2,"completed":1,"failed":1,"latest_updated_at":"2026-08-03T15:59:00Z"},
      "sources":{"state":"available","visible_count":4,"has_more":false,"healthy":1,"degraded":1,"stale":1,"unavailable":1,"latest_collected_at":"2026-08-03T15:58:00Z"},
      "alerts":{"state":"available","visible_count":3,"has_more":false,"open":2,"resolved":1,"critical_open":1,"awaiting_review":1,"latest_detected_at":"2026-08-03T15:57:00Z"},
      "regressions":{"state":"unavailable","passing_checks":null,"failing_checks":null,"latest_completed_at":null,"summary":"No durable production regression authority is configured."}
    }
    """
    return try CommandCenterOverview.decoder.decode(
        CommandCenterOverview.self,
        from: Data(json.utf8)
    )
}
