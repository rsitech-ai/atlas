import Foundation

public protocol WorkspaceOverviewLoading: Sendable {
    func loadOverview() async throws -> CommandCenterOverview
}

public struct WorkspaceOverviewClient: WorkspaceOverviewLoading {
    public typealias DataLoader = @Sendable (URLRequest) async throws -> (Data, URLResponse)

    public static let maximumResponseBytes = 1_048_576
    private let configuration: LocalEngineConfiguration
    private let identity: LocalWorkspaceIdentity
    private let dataLoader: DataLoader?

    public init(
        identity: LocalWorkspaceIdentity,
        configuration: LocalEngineConfiguration = .resolve(),
        dataLoader: DataLoader? = nil
    ) {
        self.identity = identity
        self.configuration = configuration
        self.dataLoader = dataLoader
    }

    public init(
        identity: LocalWorkspaceIdentity,
        dataLoader: @escaping DataLoader
    ) {
        self.init(
            identity: identity,
            configuration: .resolve(environment: ["RSI_ATLAS_ALLOW_LOOPBACK_TCP": "1"]),
            dataLoader: dataLoader
        )
    }

    public func loadOverview() async throws -> CommandCenterOverview {
        let traceID = UUID()
        let endpoint = configuration.httpBaseURL.appending(
            path: "v1/workspaces/\(identity.workspaceID.uuidString.lowercased())/command-center"
        )
        var request = URLRequest(
            url: endpoint,
            cachePolicy: .reloadIgnoringLocalAndRemoteCacheData,
            timeoutInterval: 5
        )
        request.httpMethod = "GET"
        request.setValue(
            identity.tenantID.uuidString.lowercased(),
            forHTTPHeaderField: "x-rsi-tenant-id"
        )
        request.setValue(
            identity.actorID.uuidString.lowercased(),
            forHTTPHeaderField: "x-rsi-actor-id"
        )
        request.setValue(
            traceID.uuidString.lowercased(),
            forHTTPHeaderField: "x-rsi-trace-id"
        )

        let data: Data
        let response: URLResponse
        do {
            if let dataLoader {
                (data, response) = try await dataLoader(request)
            } else {
                (data, response) = try await LocalEngineHTTP(configuration: configuration)
                    .perform(request, maximumResponseBytes: Self.maximumResponseBytes)
            }
        } catch is CancellationError {
            throw CancellationError()
        } catch let error as URLError where error.code == .cancelled {
            throw CancellationError()
        } catch let error as LocalEngineHTTPError {
            throw EngineClientError.from(error)
        } catch let error as EngineClientError {
            throw error
        } catch {
            throw EngineClientError.transportUnavailable
        }

        guard let response = response as? HTTPURLResponse else {
            throw EngineClientError.invalidResponse
        }
        guard 200 ..< 300 ~= response.statusCode else {
            if response.statusCode == 401 || response.statusCode == 403 {
                throw EngineClientError.authenticationFailed
            }
            throw EngineClientError.httpStatus(response.statusCode)
        }
        guard data.count <= Self.maximumResponseBytes else {
            throw EngineClientError.responseTooLarge
        }

        let overview: CommandCenterOverview
        do {
            overview = try CommandCenterOverview.decoder.decode(
                CommandCenterOverview.self,
                from: data
            )
        } catch is DecodingError {
            throw EngineClientError.incompatibleContract
        }
        guard overview.context.tenantID == identity.tenantID,
              overview.context.workspaceID == identity.workspaceID,
              overview.context.actorID == identity.actorID,
              overview.context.traceID == traceID
        else {
            throw EngineClientError.incompatibleContract
        }
        return overview
    }
}
