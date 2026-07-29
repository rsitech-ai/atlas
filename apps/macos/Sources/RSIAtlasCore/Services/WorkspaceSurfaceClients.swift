import Foundation

public enum LoopbackClientError: Error, Equatable, LocalizedError, Sendable {
    case invalidResponse
    case httpStatus(Int)
    case incompatibleContract
    case transportUnavailable
    case authenticationFailed
    case authenticationRequired

    public var errorDescription: String? {
        switch self {
        case .invalidResponse:
            "The local engine returned an invalid response."
        case let .httpStatus(code):
            "The local engine returned HTTP \(code)."
        case .incompatibleContract:
            "The local engine returned incompatible evidence."
        case .transportUnavailable:
            "The local engine could not be reached. No remote fallback was used."
        case .authenticationFailed:
            "Local engine IPC authentication failed."
        case .authenticationRequired:
            "Local engine IPC token is missing for Unix-domain transport."
        }
    }

    public static func from(_ error: LocalEngineHTTPError) -> LoopbackClientError {
        switch error {
        case .invalidResponse:
            .invalidResponse
        case let .httpStatus(code):
            .httpStatus(code)
        case .responseTooLarge:
            .invalidResponse
        case .transportUnavailable:
            .transportUnavailable
        case .authenticationFailed:
            .authenticationFailed
        case .authenticationRequired:
            .authenticationRequired
        }
    }
}

public protocol ComparisonSurfacing: Sendable {
    func listObservationJSON(limit: Int) async throws -> [[String: Any]]
    func timeline(observationJSON: [[String: Any]]) async throws -> TimelinePayloadDTO
}

public struct ComparisonClient: ComparisonSurfacing {
    public static let maximumResponseBytes = 2_097_152
    private let configuration: LocalEngineConfiguration
    private let identity: LocalWorkspaceIdentity
    private let http: LocalEngineHTTP

    public init(
        identity: LocalWorkspaceIdentity,
        configuration: LocalEngineConfiguration = .resolve(),
        session: URLSession = .shared
    ) {
        self.identity = identity
        self.configuration = configuration
        http = LocalEngineHTTP(configuration: configuration, urlSession: session)
    }

    public func listObservationJSON(limit: Int = 50) async throws -> [[String: Any]] {
        var components = URLComponents(
            url: configuration.httpBaseURL
                .appending(path: "v1/workspaces/\(identity.workspaceID.uuidString.lowercased())/observations"),
            resolvingAgainstBaseURL: false
        )!
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        components.queryItems = [
            URLQueryItem(name: "limit", value: String(limit)),
            URLQueryItem(name: "as_of", value: formatter.string(from: Date())),
        ]
        let data = try await LoopbackJSON.data(
            URLRequest(url: components.url!, method: "GET"),
            identity: identity,
            http: http,
            maximumResponseBytes: Self.maximumResponseBytes
        )
        guard
            let root = try JSONSerialization.jsonObject(with: data) as? [String: Any],
            let observations = root["observations"] as? [[String: Any]]
        else {
            throw LoopbackClientError.incompatibleContract
        }
        return observations
    }

    public func timeline(observationJSON: [[String: Any]]) async throws -> TimelinePayloadDTO {
        let url = configuration.httpBaseURL
            .appending(path: "v1/workspaces/\(identity.workspaceID.uuidString.lowercased())/monitoring:timeline")
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        request.httpBody = try JSONSerialization.data(withJSONObject: [
            "observations": observationJSON,
            "as_of": formatter.string(from: Date()),
        ])
        let response: TimelineResponseDTO = try await LoopbackJSON.send(
            request,
            identity: identity,
            http: http,
            maximumResponseBytes: Self.maximumResponseBytes
        )
        return response.timeline
    }
}

public protocol ChunkInspecting: Sendable {
    func listChunkSets(documentVersionID: String) async throws -> [ChunkSetSummaryDTO]
    func chunkSet(chunkSetID: String) async throws -> ChunkSetEvidenceDTO
}

public struct ChunkInspectClient: ChunkInspecting {
    public static let maximumResponseBytes = 2_097_152
    private let configuration: LocalEngineConfiguration
    private let identity: LocalWorkspaceIdentity
    private let http: LocalEngineHTTP

    public init(
        identity: LocalWorkspaceIdentity,
        configuration: LocalEngineConfiguration = .resolve(),
        session: URLSession = .shared
    ) {
        self.identity = identity
        self.configuration = configuration
        http = LocalEngineHTTP(configuration: configuration, urlSession: session)
    }

    public func listChunkSets(documentVersionID: String) async throws -> [ChunkSetSummaryDTO] {
        let encoded = documentVersionID.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed)
            ?? documentVersionID
        let url = configuration.httpBaseURL
            .appending(
                path: "v1/workspaces/\(identity.workspaceID.uuidString.lowercased())/canonical/\(encoded)/chunk-sets"
            )
        return try await LoopbackJSON.send(
            URLRequest(url: url, method: "GET"),
            identity: identity,
            http: http,
            maximumResponseBytes: Self.maximumResponseBytes
        )
    }

    public func chunkSet(chunkSetID: String) async throws -> ChunkSetEvidenceDTO {
        let encoded = chunkSetID.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? chunkSetID
        let url = configuration.httpBaseURL
            .appending(
                path: "v1/workspaces/\(identity.workspaceID.uuidString.lowercased())/chunk-sets/\(encoded)"
            )
        return try await LoopbackJSON.send(
            URLRequest(url: url, method: "GET"),
            identity: identity,
            http: http,
            maximumResponseBytes: Self.maximumResponseBytes
        )
    }
}

enum LoopbackJSON {
    static func send<T: Decodable>(
        _ request: URLRequest,
        identity: LocalWorkspaceIdentity,
        http: LocalEngineHTTP,
        maximumResponseBytes: Int
    ) async throws -> T {
        let data = try await data(
            request,
            identity: identity,
            http: http,
            maximumResponseBytes: maximumResponseBytes
        )
        do {
            return try JSONDecoder().decode(T.self, from: data)
        } catch {
            throw LoopbackClientError.incompatibleContract
        }
    }

    static func data(
        _ request: URLRequest,
        identity: LocalWorkspaceIdentity,
        http: LocalEngineHTTP,
        maximumResponseBytes: Int
    ) async throws -> Data {
        var request = request
        request.setValue(identity.tenantID.uuidString.lowercased(), forHTTPHeaderField: "x-rsi-tenant-id")
        request.setValue(identity.actorID.uuidString.lowercased(), forHTTPHeaderField: "x-rsi-actor-id")
        request.setValue(UUID().uuidString.lowercased(), forHTTPHeaderField: "x-rsi-trace-id")
        request.setValue("application/json", forHTTPHeaderField: "accept")
        if request.httpBody != nil {
            request.setValue("application/json", forHTTPHeaderField: "content-type")
        }
        do {
            let (data, _) = try await http.perform(request, maximumResponseBytes: maximumResponseBytes)
            return data
        } catch let error as LocalEngineHTTPError {
            throw LoopbackClientError.from(error)
        } catch let error as LoopbackClientError {
            throw error
        } catch {
            throw LoopbackClientError.transportUnavailable
        }
    }
}

private extension URLRequest {
    init(url: URL, method: String) {
        self.init(url: url)
        httpMethod = method
    }
}
