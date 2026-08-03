import Foundation
import Testing

@testable import RSIAtlasCore

@Suite(.serialized)
struct ResearchWorkflowClientTests {
    @Test
    func decodesFailedRepairReviewCheckpoint() throws {
        let payload = Data(
            """
            {
              "workflow_id": "595fbb4f-f2a2-0f28-73ed-22aa2fd3e3fa",
              "query_id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
              "step": "repair_review_required",
              "run_id": "retrievalrun:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
              "report_id": "report:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
              "repair_task_id": "report-repair:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
              "repair_revalidation_id": "report-repair-revalidation:dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd",
              "detail": "Second bounded repair failed; analyst disposition required",
              "updated_at": "2026-08-03T12:00:00Z"
            }
            """.utf8
        )

        let checkpoint = try JSONDecoder().decode(ResearchWorkflowCheckpoint.self, from: payload)

        #expect(checkpoint.step == .repairReviewRequired)
        #expect(checkpoint.repairTaskID?.hasPrefix("report-repair:") == true)
        #expect(
            checkpoint.repairRevalidationID?.hasPrefix("report-repair-revalidation:") == true
        )
        #expect(checkpoint.numericalValidationID == nil)
        #expect(checkpoint.citationValidationID == nil)
        #expect(checkpoint.lineageValidationID == nil)
    }

    @Test
    func sendsTypedResearchRequestsWithoutReconstructingPersistedState() async throws {
        let recorder = ResearchRequestRecorder()
        ResearchURLProtocol.install(recorder: recorder)
        defer { ResearchURLProtocol.reset() }

        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [ResearchURLProtocol.self]
        let session = URLSession(configuration: configuration)
        let client = ResearchWorkflowClient(
            identity: researchIdentity,
            configuration: LocalEngineConfiguration(
                mode: .loopbackTCP(baseURL: URL(string: "http://127.0.0.1:8765")!),
                tokenPath: URL(filePath: "/private/tmp/rsi-atlas-research-client.token"),
                token: nil
            ),
            session: session
        )

        let context = try await client.context()
        #expect(context.documents.count == 1)

        let detail = try await client.detail(workflowID: researchWorkflowID)
        #expect(detail.checkpoint.workflowID == researchWorkflowID)

        let started = try await client.start(
            ResearchStartRequest(
                queryText: "What changed?",
                title: "Protocol review",
                queryID: researchQueryID,
                documentVersionID: "doc-v1",
                chunkSetID: "chunk-set-v1"
            )
        )
        #expect(started.checkpoint.queryID == researchQueryID)

        _ = try await client.resume(workflowID: researchWorkflowID)
        _ = try await client.decide(
            workflowID: researchWorkflowID,
            action: .approve,
            rationale: "The cited evidence supports the report.",
            decisionID: researchDecisionID
        )
        let attempts = try await client.list()
        #expect(attempts.count == 1)

        let requests = recorder.requests
        #expect(requests.map(\.httpMethod) == ["GET", "GET", "POST", "POST", "POST", "GET"])
        #expect(requests.map(\.urlPath) == [
            "/v1/workspaces/\(researchIdentity.workspaceID.uuidString.lowercased())/research-context",
            "/v1/workspaces/\(researchIdentity.workspaceID.uuidString.lowercased())/research/workflows/\(researchWorkflowID.uuidString.lowercased())",
            "/v1/workspaces/\(researchIdentity.workspaceID.uuidString.lowercased())/research/workflows:start",
            "/v1/workspaces/\(researchIdentity.workspaceID.uuidString.lowercased())/research/workflows/\(researchWorkflowID.uuidString.lowercased()):resume",
            "/v1/workspaces/\(researchIdentity.workspaceID.uuidString.lowercased())/research/workflows/\(researchWorkflowID.uuidString.lowercased()):resume",
            "/v1/workspaces/\(researchIdentity.workspaceID.uuidString.lowercased())/research/workflows",
        ])

        for request in requests {
            #expect(request.headers["x-rsi-tenant-id"] == researchIdentity.tenantID.uuidString.lowercased())
            #expect(request.headers["x-rsi-actor-id"] == researchIdentity.actorID.uuidString.lowercased())
            #expect(request.headers["accept"] == "application/json")
        }

        #expect(try decodedObject(requests[3].body).isEmpty)
        let decisionBody = try decodedObject(requests[4].body)
        #expect(Set(decisionBody.keys) == ["action", "rationale", "decision_id"])
        #expect(decisionBody["action"] as? String == "approve")
        #expect(decisionBody["rationale"] as? String == "The cited evidence supports the report.")
        #expect(decisionBody["decision_id"] as? String == researchDecisionID.uuidString.lowercased())

        let startBody = try decodedObject(requests[2].body)
        #expect(Set(startBody.keys) == ["query", "title"])
        let query = try #require(startBody["query"] as? [String: Any])
        #expect(query["query_id"] as? String == researchQueryID.uuidString.lowercased())
        #expect(query["document_version_ids"] as? [String] == ["doc-v1"])
        #expect(query["chunk_set_ids"] as? [String] == ["chunk-set-v1"])
    }

    @Test
    func mapsContractAndHTTPFailures() async throws {
        let recorder = ResearchRequestRecorder()
        ResearchURLProtocol.install(recorder: recorder)
        defer { ResearchURLProtocol.reset() }
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [ResearchURLProtocol.self]
        let client = ResearchWorkflowClient(
            identity: researchIdentity,
            configuration: LocalEngineConfiguration(
                mode: .loopbackTCP(baseURL: URL(string: "http://127.0.0.1:8765")!),
                tokenPath: URL(filePath: "/private/tmp/rsi-atlas-research-client.token"),
                token: nil
            ),
            session: URLSession(configuration: configuration)
        )

        recorder.override = .init(statusCode: 404, body: Data("{}".utf8))
        await #expect(throws: LoopbackClientError.httpStatus(404)) {
            try await client.detail(workflowID: researchWorkflowID)
        }

        recorder.override = .init(statusCode: 409, body: Data("{}".utf8))
        await #expect(throws: LoopbackClientError.httpStatus(409)) {
            try await client.decide(
                workflowID: researchWorkflowID,
                action: .reject,
                rationale: "Conflicts with the accepted decision.",
                decisionID: researchDecisionID
            )
        }

        recorder.override = .init(statusCode: 422, body: Data("{}".utf8))
        await #expect(throws: LoopbackClientError.httpStatus(422)) {
            try await client.resume(workflowID: researchWorkflowID)
        }

        recorder.override = .init(statusCode: 200, body: Data("{}".utf8))
        await #expect(throws: LoopbackClientError.incompatibleContract) {
            try await client.context()
        }

        recorder.override = .init(
            statusCode: 200,
            body: Data(repeating: 0x41, count: ResearchWorkflowClient.maximumResponseBytes + 1)
        )
        await #expect(throws: LoopbackClientError.invalidResponse) {
            try await client.context()
        }
    }
}

private struct RecordedResearchRequest: Sendable {
    let httpMethod: String
    let urlPath: String
    let headers: [String: String]
    let body: Data?
}

private final class ResearchRequestRecorder: @unchecked Sendable {
    struct Response: Sendable {
        let statusCode: Int
        let body: Data
    }

    private let lock = NSLock()
    private var storage: [RecordedResearchRequest] = []
    private var responseOverride: Response?

    var requests: [RecordedResearchRequest] {
        lock.withLock { storage }
    }

    var override: Response? {
        get { lock.withLock { responseOverride } }
        set { lock.withLock { responseOverride = newValue } }
    }

    func record(_ request: URLRequest) {
        lock.withLock {
            storage.append(
                RecordedResearchRequest(
                    httpMethod: request.httpMethod ?? "GET",
                    urlPath: request.url?.path ?? "",
                    headers: Dictionary(
                        uniqueKeysWithValues: (request.allHTTPHeaderFields ?? [:]).map {
                            ($0.key.lowercased(), $0.value)
                        }
                    ),
                    body: request.httpBody ?? request.httpBodyStream.flatMap(readAll)
                )
            )
        }
    }

    func response(for request: URLRequest) throws -> Response {
        if let response = override {
            return response
        }
        let path = request.url?.path ?? ""
        if path.hasSuffix("/research-context") {
            return Response(statusCode: 200, body: try fixture(named: "research_context_v1"))
        }
        if path.contains("/research/workflows/"), request.httpMethod == "GET" {
            let detail = try JSONSerialization.jsonObject(
                with: fixture(named: "research_workflow_detail_v1")
            )
            return Response(
                statusCode: 200,
                body: try JSONSerialization.data(withJSONObject: ["workflow": detail])
            )
        }
        if path.hasSuffix("/research/workflows") {
            return Response(
                statusCode: 200,
                body: try JSONSerialization.data(withJSONObject: [
                    "workflows": [
                        [
                            "checkpoint": checkpointObject(),
                            "title": "Protocol review",
                        ],
                    ],
                ])
            )
        }
        return Response(
            statusCode: 200,
            body: try JSONSerialization.data(withJSONObject: [
                "checkpoint": checkpointObject(),
                "interrupted": true,
            ])
        )
    }
}

private final class ResearchURLProtocol: URLProtocol, @unchecked Sendable {
    private static let lock = NSLock()
    nonisolated(unsafe) private static var recorder: ResearchRequestRecorder?

    static func install(recorder: ResearchRequestRecorder) {
        lock.withLock { self.recorder = recorder }
    }

    static func reset() {
        lock.withLock { recorder = nil }
    }

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        do {
            let recorder = try Self.lock.withLock {
                guard let recorder = Self.recorder else {
                    throw URLError(.badServerResponse)
                }
                return recorder
            }
            recorder.record(request)
            let result = try recorder.response(for: request)
            let response = HTTPURLResponse(
                url: request.url!,
                statusCode: result.statusCode,
                httpVersion: "HTTP/1.1",
                headerFields: nil
            )!
            client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
            client?.urlProtocol(self, didLoad: result.body)
            client?.urlProtocolDidFinishLoading(self)
        } catch {
            client?.urlProtocol(self, didFailWithError: error)
        }
    }

    override func stopLoading() {}
}

private let researchIdentity = LocalWorkspaceIdentity(
    tenantID: UUID(uuidString: "11111111-1111-4111-8111-111111111111")!,
    workspaceID: UUID(uuidString: "22222222-2222-4222-8222-222222222222")!,
    actorID: UUID(uuidString: "33333333-3333-4333-8333-333333333333")!
)
private let researchWorkflowID = UUID(uuidString: "595fbb4f-f2a2-0f28-73ed-22aa2fd3e3fa")!
private let researchQueryID = UUID(uuidString: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")!
private let researchDecisionID = UUID(uuidString: "cccccccc-cccc-4ccc-8ccc-cccccccccccc")!

private func fixture(named name: String) throws -> Data {
    let url = try #require(Bundle.module.url(forResource: name, withExtension: "json"))
    return try Data(contentsOf: url)
}

private func checkpointObject() -> [String: Any] {
    [
        "workflow_id": researchWorkflowID.uuidString.lowercased(),
        "query_id": researchQueryID.uuidString.lowercased(),
        "step": "awaiting_human",
        "run_id": "run-1",
        "packet_id": "packet-1",
        "finding_task_id": "finding-1",
        "report_id": "report-1",
        "detail": "Awaiting analyst review.",
        "updated_at": "2026-07-28T12:00:00Z",
    ]
}

private func decodedObject(_ data: Data?) throws -> [String: Any] {
    guard let data else { return [:] }
    return try #require(JSONSerialization.jsonObject(with: data) as? [String: Any])
}

private func readAll(_ stream: InputStream) -> Data {
    stream.open()
    defer { stream.close() }
    var result = Data()
    var buffer = [UInt8](repeating: 0, count: 4_096)
    while stream.hasBytesAvailable {
        let count = stream.read(&buffer, maxLength: buffer.count)
        guard count > 0 else { break }
        result.append(buffer, count: count)
    }
    return result
}
