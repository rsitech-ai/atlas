import Foundation

public struct ResearchStartRequest: Sendable, Equatable {
    public let queryText: String
    public let title: String
    public let queryID: UUID
    public let documentVersionID: String
    public let chunkSetID: String

    public init(
        queryText: String,
        title: String,
        queryID: UUID = UUID(),
        documentVersionID: String,
        chunkSetID: String
    ) {
        self.queryText = queryText
        self.title = title
        self.queryID = queryID
        self.documentVersionID = documentVersionID
        self.chunkSetID = chunkSetID
    }
}

public protocol ResearchWorkflowing: Sendable {
    func context() async throws -> ResearchContextProjection
    func detail(workflowID: UUID) async throws -> ResearchWorkflowDetail
    func start(_ request: ResearchStartRequest) async throws -> ResearchWorkflowResponse
    func resume(workflowID: UUID) async throws -> ResearchWorkflowResponse
    func decide(
        workflowID: UUID,
        action: ResearchReviewAction,
        rationale: String,
        decisionID: UUID
    ) async throws -> ResearchWorkflowResponse
    func list() async throws -> [ResearchWorkflowAttempt]
}

public struct ResearchWorkflowClient: ResearchWorkflowing {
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

    public func context() async throws -> ResearchContextProjection {
        try await send(
            URLRequest(
                url: workspaceURL.appending(path: "research-context"),
                method: "GET"
            )
        )
    }

    public func detail(workflowID: UUID) async throws -> ResearchWorkflowDetail {
        let response: ResearchWorkflowDetailResponse = try await send(
            URLRequest(
                url: workflowsURL.appending(path: workflowID.uuidString.lowercased()),
                method: "GET"
            )
        )
        return response.workflow
    }

    public func start(_ request: ResearchStartRequest) async throws -> ResearchWorkflowResponse {
        var httpRequest = URLRequest(
            url: workspaceURL.appending(path: "research/workflows:start")
        )
        httpRequest.httpMethod = "POST"
        httpRequest.httpBody = try JSONSerialization.data(withJSONObject: [
            "title": request.title,
            "query": Self.queryPayload(identity: identity, request: request),
        ])
        return try await send(httpRequest)
    }

    public func resume(workflowID: UUID) async throws -> ResearchWorkflowResponse {
        try await resume(
            workflowID: workflowID,
            body: [:]
        )
    }

    public func decide(
        workflowID: UUID,
        action: ResearchReviewAction,
        rationale: String,
        decisionID: UUID
    ) async throws -> ResearchWorkflowResponse {
        try await resume(
            workflowID: workflowID,
            body: [
                "action": action.rawValue,
                "rationale": rationale,
                "decision_id": decisionID.uuidString.lowercased(),
            ]
        )
    }

    public func list() async throws -> [ResearchWorkflowAttempt] {
        let response: ResearchWorkflowListResponse = try await send(
            URLRequest(url: workflowsURL, method: "GET")
        )
        return response.workflows
    }

    private var workspaceURL: URL {
        configuration.httpBaseURL.appending(
            path: "v1/workspaces/\(identity.workspaceID.uuidString.lowercased())"
        )
    }

    private var workflowsURL: URL {
        workspaceURL.appending(path: "research/workflows")
    }

    private func resume(
        workflowID: UUID,
        body: [String: Any]
    ) async throws -> ResearchWorkflowResponse {
        var request = URLRequest(
            url: workspaceURL.appending(
                path: "research/workflows/\(workflowID.uuidString.lowercased()):resume"
            )
        )
        request.httpMethod = "POST"
        request.httpBody = try JSONSerialization.data(withJSONObject: body)
        return try await send(request)
    }

    private func send<T: Decodable>(_ request: URLRequest) async throws -> T {
        try await LoopbackJSON.send(
            request,
            identity: identity,
            http: http,
            maximumResponseBytes: Self.maximumResponseBytes
        )
    }

    private static func queryPayload(
        identity: LocalWorkspaceIdentity,
        request: ResearchStartRequest
    ) -> [String: Any] {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        return [
            "schema_version": "1.0.0",
            "query_id": request.queryID.uuidString.lowercased(),
            "context": [
                "tenant_id": identity.tenantID.uuidString.lowercased(),
                "workspace_id": identity.workspaceID.uuidString.lowercased(),
                "actor_id": identity.actorID.uuidString.lowercased(),
                "trace_id": UUID().uuidString.lowercased(),
            ],
            "text": request.queryText,
            "query_family": "narrative_explanation",
            "subject_ids": [],
            "document_version_ids": [request.documentVersionID],
            "chunk_set_ids": [request.chunkSetID],
            "as_of": formatter.string(from: Date()),
            "latency_budget_ms": 5_000,
            "context_budget_tokens": 2_048,
        ]
    }
}

private extension URLRequest {
    init(url: URL, method: String) {
        self.init(url: url)
        httpMethod = method
    }
}
