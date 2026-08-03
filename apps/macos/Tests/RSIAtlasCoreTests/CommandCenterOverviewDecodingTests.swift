import Foundation
import Testing

@testable import RSIAtlasCore

struct CommandCenterOverviewDecodingTests {
    @Test
    func decodesStrictBoundedWorkspaceOverview() throws {
        let overview = try fixtureOverview()

        #expect(overview.schemaVersion == "1.0.0")
        #expect(overview.workflows.visibleCount == 5)
        #expect(!overview.workflows.hasMore)
        #expect(overview.sources.healthy == 1)
        #expect(overview.alerts.criticalOpen == 1)
        #expect(overview.regressions.state == .unavailable)
        #expect(overview.regressions.passingChecks == nil)
    }

    @Test
    func rejectsUnknownFieldsAndInconsistentVisibleCounts() throws {
        let fixture = try fixtureOverviewData()
        let unknown = try #require(String(data: fixture, encoding: .utf8))
            .replacingOccurrences(
                of: "\"has_more\": false,",
                with: "\"has_more\": false, \"surprise\": true,"
            )
        #expect(throws: DecodingError.self) {
            try CommandCenterOverview.decoder.decode(
                CommandCenterOverview.self,
                from: Data(unknown.utf8)
            )
        }

        let inconsistent = try #require(String(data: fixture, encoding: .utf8))
            .replacingOccurrences(
                of: "\"visible_count\": 5",
                with: "\"visible_count\": 6"
            )
        #expect(throws: DecodingError.self) {
            try CommandCenterOverview.decoder.decode(
                CommandCenterOverview.self,
                from: Data(inconsistent.utf8)
            )
        }
    }

    @Test
    func rejectsUnavailableRegressionWithInventedRunEvidence() throws {
        let invalid = try #require(String(data: fixtureOverviewData(), encoding: .utf8))
            .replacingOccurrences(of: "\"passing_checks\": null", with: "\"passing_checks\": 12")

        #expect(throws: DecodingError.self) {
            try CommandCenterOverview.decoder.decode(
                CommandCenterOverview.self,
                from: Data(invalid.utf8)
            )
        }
    }

    @Test
    func rejectsTruncationBelowFullWindowAndNonUTCTimestamps() throws {
        let fixture = try #require(String(data: fixtureOverviewData(), encoding: .utf8))
        let falseTruncation = fixture.replacingOccurrences(
            of: "\"has_more\": false,",
            with: "\"has_more\": true,",
            options: [],
            range: fixture.range(of: "\"has_more\": false,")
        )
        #expect(throws: DecodingError.self) {
            try CommandCenterOverview.decoder.decode(
                CommandCenterOverview.self,
                from: Data(falseTruncation.utf8)
            )
        }

        let nonUTC = fixture.replacingOccurrences(
            of: "2026-08-03T16:00:00Z",
            with: "2026-08-03T17:00:00+01:00"
        )
        #expect(throws: DecodingError.self) {
            try CommandCenterOverview.decoder.decode(
                CommandCenterOverview.self,
                from: Data(nonUTC.utf8)
            )
        }
    }
}

func fixtureOverview() throws -> CommandCenterOverview {
    try CommandCenterOverview.decoder.decode(
        CommandCenterOverview.self,
        from: fixtureOverviewData()
    )
}

func fixtureOverviewData() throws -> Data {
    let fixtureURL = try #require(
        Bundle.module.url(forResource: "command_center_overview_v1", withExtension: "json")
    )
    return try Data(contentsOf: fixtureURL)
}
