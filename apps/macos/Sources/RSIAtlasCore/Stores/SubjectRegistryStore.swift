import Observation

public enum SubjectRegistryFailure: Sendable, Equatable {
    case unavailable
    case invalidResponse
    case httpStatus(Int)
    case responseTooLarge
    case incompatibleContract

    public var title: String {
        switch self {
        case .unavailable: "Subject registry unavailable"
        case .invalidResponse, .httpStatus: "Subject registry request failed"
        case .responseTooLarge, .incompatibleContract: "Subject registry response rejected"
        }
    }

    public var message: String {
        switch self {
        case .unavailable:
            "The local subject registry could not be reached. No remote fallback was used."
        case .invalidResponse:
            "The local endpoint did not return an HTTP response."
        case let .httpStatus(statusCode):
            "The local engine returned HTTP \(statusCode)."
        case .responseTooLarge:
            "The subject registry exceeded the safe response limit."
        case .incompatibleContract:
            "The local engine returned incompatible subject authority."
        }
    }
}

public enum SubjectRegistryLoadState: Sendable, Equatable {
    case idle
    case loading
    case loaded(
        snapshot: SubjectRegistrySnapshot,
        isRefreshing: Bool,
        refreshFailure: SubjectRegistryFailure?
    )
    case failed(SubjectRegistryFailure)

    var currentSnapshot: SubjectRegistrySnapshot? {
        guard case let .loaded(snapshot, _, _) = self else { return nil }
        return snapshot
    }
}

@MainActor
@Observable
public final class SubjectRegistryStore {
    public private(set) var state: SubjectRegistryLoadState = .idle
    private let loader: any SubjectRegistryLoading
    private var loadGeneration = 0

    public init(loader: any SubjectRegistryLoading) {
        self.loader = loader
    }

    public func reload() async {
        await load(preferredSubjectID: state.currentSnapshot?.selectedSubjectID)
    }

    public func select(subjectID: String) async {
        guard state.currentSnapshot?.selectedSubjectID != subjectID else { return }
        await load(preferredSubjectID: subjectID)
    }

    private func load(preferredSubjectID: String?) async {
        loadGeneration += 1
        let generation = loadGeneration
        let prior = state.currentSnapshot
        if let prior {
            state = .loaded(snapshot: prior, isRefreshing: true, refreshFailure: nil)
        } else {
            state = .loading
        }
        do {
            let snapshot = try await loader.loadRegistry(preferredSubjectID: preferredSubjectID)
            guard generation == loadGeneration else { return }
            state = .loaded(snapshot: snapshot, isRefreshing: false, refreshFailure: nil)
        } catch is CancellationError {
            guard generation == loadGeneration else { return }
            state = prior.map {
                .loaded(snapshot: $0, isRefreshing: false, refreshFailure: nil)
            } ?? .idle
        } catch {
            guard generation == loadGeneration else { return }
            let failure = Self.failure(for: error)
            state = prior.map {
                .loaded(snapshot: $0, isRefreshing: false, refreshFailure: failure)
            } ?? .failed(failure)
        }
    }

    private static func failure(for error: any Error) -> SubjectRegistryFailure {
        guard let clientError = error as? EngineClientError else { return .unavailable }
        switch clientError {
        case .invalidResponse: return .invalidResponse
        case let .httpStatus(statusCode): return .httpStatus(statusCode)
        case .responseTooLarge: return .responseTooLarge
        case .incompatibleContract: return .incompatibleContract
        case .authenticationFailed, .authenticationRequired, .transportUnavailable:
            return .unavailable
        }
    }
}
