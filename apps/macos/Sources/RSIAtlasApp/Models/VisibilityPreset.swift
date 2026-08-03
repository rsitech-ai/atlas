import Foundation

enum VisibilityPreset: String, CaseIterable, Identifiable {
    case analyst
    case advanced
    case engineering

    static let storageKey = "ai.rsitech.RSIAtlas.visibilityPreset"
    static let accessibilityIdentifier = "navigation.visibility_preset"

    var id: Self { self }

    var title: String {
        switch self {
        case .analyst:
            "Analyst"
        case .advanced:
            "Advanced"
        case .engineering:
            "Engineering"
        }
    }

    var scopeSummary: String {
        switch self {
        case .analyst:
            "Research and evidence workspaces"
        case .advanced:
            "Research plus installed execution detail"
        case .engineering:
            "All currently installed workspaces"
        }
    }

    var destinations: [WorkspaceDestination] {
        switch self {
        case .analyst:
            [.commandCenter, .protocolsAssets, .evidence, .research, .comparison]
        case .advanced, .engineering:
            WorkspaceDestination.allCases
        }
    }

    static func resolve(rawValue: String?) -> Self {
        guard let rawValue else { return .analyst }
        return Self(rawValue: rawValue) ?? .analyst
    }

    func normalizedSelection(
        _ selection: WorkspaceDestination?
    ) -> WorkspaceDestination? {
        guard let selection else { return nil }
        return destinations.contains(selection) ? selection : .commandCenter
    }

    func presetEnsuringVisibility(of destination: WorkspaceDestination) -> Self {
        if destinations.contains(destination) {
            return self
        }
        switch destination {
        case .chunks:
            return .advanced
        case .commandCenter, .protocolsAssets, .evidence, .research, .comparison:
            return .analyst
        }
    }
}
