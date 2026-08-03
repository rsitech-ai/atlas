import Observation

public enum WorkspaceOverviewFailure: Sendable, Equatable {
    case unavailable
    case invalidResponse
    case httpStatus(Int)
    case responseTooLarge
    case incompatibleContract

    public var title: String {
        switch self {
        case .unavailable:
            "Workspace evidence unavailable"
        case .invalidResponse, .httpStatus:
            "Workspace evidence request failed"
        case .responseTooLarge, .incompatibleContract:
            "Workspace evidence rejected"
        }
    }

    public var message: String {
        switch self {
        case .unavailable:
            "The local workspace evidence could not be reached. No remote fallback was used."
        case .invalidResponse:
            "The local endpoint did not return an HTTP response."
        case let .httpStatus(statusCode):
            "The local engine returned HTTP \(statusCode)."
        case .responseTooLarge:
            "The workspace evidence exceeded the safe response limit."
        case .incompatibleContract:
            "The local engine returned incompatible workspace evidence."
        }
    }
}

public enum WorkspaceOverviewLoadState: Sendable, Equatable {
    case idle
    case loading
    case loaded(
        overview: CommandCenterOverview,
        isRefreshing: Bool,
        refreshFailure: WorkspaceOverviewFailure?
    )
    case failed(WorkspaceOverviewFailure)

    var currentOverview: CommandCenterOverview? {
        guard case let .loaded(overview, _, _) = self else { return nil }
        return overview
    }
}

@MainActor
@Observable
public final class WorkspaceOverviewStore {
    public private(set) var state: WorkspaceOverviewLoadState = .idle
    private let loader: any WorkspaceOverviewLoading
    private var reloadGeneration = 0

    public init(loader: any WorkspaceOverviewLoading) {
        self.loader = loader
    }

    public func reload() async {
        reloadGeneration += 1
        let generation = reloadGeneration
        let priorOverview = state.currentOverview
        if let priorOverview {
            state = .loaded(
                overview: priorOverview,
                isRefreshing: true,
                refreshFailure: nil
            )
        } else {
            state = .loading
        }
        do {
            let overview = try await loader.loadOverview()
            guard generation == reloadGeneration else { return }
            state = .loaded(
                overview: overview,
                isRefreshing: false,
                refreshFailure: nil
            )
        } catch is CancellationError {
            guard generation == reloadGeneration else { return }
            if let priorOverview {
                state = .loaded(
                    overview: priorOverview,
                    isRefreshing: false,
                    refreshFailure: nil
                )
            } else {
                state = .idle
            }
        } catch {
            guard generation == reloadGeneration else { return }
            let failure = Self.failure(for: error)
            if let priorOverview {
                state = .loaded(
                    overview: priorOverview,
                    isRefreshing: false,
                    refreshFailure: failure
                )
            } else {
                state = .failed(failure)
            }
        }
    }

    private static func failure(for error: any Error) -> WorkspaceOverviewFailure {
        guard let clientError = error as? EngineClientError else {
            return .unavailable
        }
        switch clientError {
        case .invalidResponse:
            return .invalidResponse
        case let .httpStatus(statusCode):
            return .httpStatus(statusCode)
        case .responseTooLarge:
            return .responseTooLarge
        case .incompatibleContract:
            return .incompatibleContract
        case .authenticationFailed, .authenticationRequired, .transportUnavailable:
            return .unavailable
        }
    }
}
