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

public struct ResearchRepairRetrievalRequest: Sendable, Equatable {
    public let queryText: String
    public let queryID: UUID
    public let subjectIDs: [String]
    public let documentVersionIDs: [String]
    public let chunkSetIDs: [String]

    public init(
        queryText: String,
        queryID: UUID = UUID(),
        subjectIDs: [String],
        documentVersionIDs: [String],
        chunkSetIDs: [String]
    ) {
        self.queryText = queryText
        self.queryID = queryID
        self.subjectIDs = subjectIDs
        self.documentVersionIDs = documentVersionIDs
        self.chunkSetIDs = chunkSetIDs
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
    func expandRepairRetrieval(
        workflowID: UUID,
        taskID: String,
        request: ResearchRepairRetrievalRequest
    ) async throws -> ResearchRepairRetrievalExpansion
    func submitRepairEdits(
        workflowID: UUID,
        taskID: String,
        edits: [ResearchRepairSectionEdit],
        expandedRunID: String?
    ) async throws -> ResearchRepairSubmission
    func regenerateRepair(
        workflowID: UUID,
        taskID: String,
        expandedRunID: String
    ) async throws -> ResearchRepairSubmission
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

    public func expandRepairRetrieval(
        workflowID: UUID,
        taskID: String,
        request: ResearchRepairRetrievalRequest
    ) async throws -> ResearchRepairRetrievalExpansion {
        var httpRequest = URLRequest(
            url: workflowsURL.appending(
                path: "\(workflowID.uuidString.lowercased())/repairs/\(taskID)/retrieval:expand"
            )
        )
        httpRequest.httpMethod = "POST"
        httpRequest.httpBody = try JSONSerialization.data(withJSONObject: [
            "query": Self.queryPayload(
                identity: identity,
                queryText: request.queryText,
                queryID: request.queryID,
                subjectIDs: request.subjectIDs,
                documentVersionIDs: request.documentVersionIDs,
                chunkSetIDs: request.chunkSetIDs
            )
        ])
        let response: ResearchRepairExpansionResponse = try await send(httpRequest)
        return response.expansion
    }

    public func submitRepairEdits(
        workflowID: UUID,
        taskID: String,
        edits: [ResearchRepairSectionEdit],
        expandedRunID: String?
    ) async throws -> ResearchRepairSubmission {
        var httpRequest = URLRequest(
            url: workflowsURL.appending(
                path: "\(workflowID.uuidString.lowercased())/repairs/\(taskID):submit-edits"
            )
        )
        httpRequest.httpMethod = "POST"
        var body: [String: Any] = [
            "edits": edits.map {
                [
                    "schema_version": $0.schemaVersion,
                    "section_id": $0.sectionID,
                    "title": $0.title,
                    "prose": $0.prose,
                ]
            }
        ]
        if let expandedRunID {
            body["expanded_run_id"] = expandedRunID
        }
        httpRequest.httpBody = try JSONSerialization.data(withJSONObject: body)
        return try await send(httpRequest)
    }

    public func regenerateRepair(
        workflowID: UUID,
        taskID: String,
        expandedRunID: String
    ) async throws -> ResearchRepairSubmission {
        var httpRequest = URLRequest(
            url: workflowsURL.appending(
                path: "\(workflowID.uuidString.lowercased())/repairs/\(taskID):regenerate"
            )
        )
        httpRequest.httpMethod = "POST"
        httpRequest.httpBody = try JSONSerialization.data(withJSONObject: [
            "expanded_run_id": expandedRunID
        ])
        return try await send(httpRequest)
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
        queryPayload(
            identity: identity,
            queryText: request.queryText,
            queryID: request.queryID,
            subjectIDs: [],
            documentVersionIDs: [request.documentVersionID],
            chunkSetIDs: [request.chunkSetID]
        )
    }

    private static func queryPayload(
        identity: LocalWorkspaceIdentity,
        queryText: String,
        queryID: UUID,
        subjectIDs: [String],
        documentVersionIDs: [String],
        chunkSetIDs: [String]
    ) -> [String: Any] {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        return [
            "schema_version": "1.0.0",
            "query_id": queryID.uuidString.lowercased(),
            "context": [
                "tenant_id": identity.tenantID.uuidString.lowercased(),
                "workspace_id": identity.workspaceID.uuidString.lowercased(),
                "actor_id": identity.actorID.uuidString.lowercased(),
                "trace_id": UUID().uuidString.lowercased(),
            ],
            "text": queryText,
            "query_family": "narrative_explanation",
            "subject_ids": subjectIDs,
            "document_version_ids": documentVersionIDs,
            "chunk_set_ids": chunkSetIDs,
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
