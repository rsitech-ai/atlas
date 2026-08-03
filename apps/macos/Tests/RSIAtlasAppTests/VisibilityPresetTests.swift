import Testing

@testable import RSIAtlasApp

struct VisibilityPresetTests {
    @Test
    func presetsExposeOnlyTheirInstalledWorkspaceScope() {
        #expect(VisibilityPreset.allCases.map(\.title) == [
            "Analyst",
            "Advanced",
            "Engineering",
        ])
        #expect(VisibilityPreset.analyst.destinations == [
            .commandCenter,
            .protocolsAssets,
            .evidence,
            .research,
            .comparison,
        ])
        #expect(VisibilityPreset.advanced.destinations == [
            .commandCenter,
            .protocolsAssets,
            .evidence,
            .research,
            .comparison,
            .chunks,
        ])
        #expect(VisibilityPreset.engineering.destinations == WorkspaceDestination.allCases)
    }

    @Test
    func invalidPersistenceFallsBackToAnalyst() {
        #expect(VisibilityPreset.resolve(rawValue: "advanced") == .advanced)
        #expect(VisibilityPreset.resolve(rawValue: "future-value") == .analyst)
        #expect(VisibilityPreset.resolve(rawValue: nil) == .analyst)
    }

    @Test
    func changingPresetPreservesVisibleSelectionAndNormalizesHiddenSelection() {
        #expect(VisibilityPreset.analyst.normalizedSelection(.research) == .research)
        #expect(VisibilityPreset.analyst.normalizedSelection(.chunks) == .commandCenter)
        #expect(VisibilityPreset.engineering.normalizedSelection(.chunks) == .chunks)
        #expect(VisibilityPreset.analyst.normalizedSelection(nil) == nil)

        #expect(VisibilityPreset.analyst.presetEnsuringVisibility(of: .chunks) == .advanced)
        #expect(VisibilityPreset.advanced.presetEnsuringVisibility(of: .chunks) == .advanced)
        #expect(VisibilityPreset.engineering.presetEnsuringVisibility(of: .chunks) == .engineering)
    }

    @Test
    func presetCopyDescribesScopeWithoutClaimingMissingModules() {
        #expect(VisibilityPreset.analyst.scopeSummary == "Research and evidence workspaces")
        #expect(VisibilityPreset.advanced.scopeSummary == "Research plus installed execution detail")
        #expect(VisibilityPreset.engineering.scopeSummary == "All currently installed workspaces")
        #expect(VisibilityPreset.accessibilityIdentifier == "navigation.visibility_preset")
    }
}
