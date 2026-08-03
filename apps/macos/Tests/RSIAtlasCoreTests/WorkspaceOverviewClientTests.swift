import Foundation
import Testing

@testable import RSIAtlasCore

struct WorkspaceOverviewClientTests {
    @Test
    func requestsExactWorkspaceRouteAndVerifiesResponseIdentity() async throws {
        let client = WorkspaceOverviewClient(identity: overviewIdentity) { request in
            #expect(
                request.url
                    == URL(
                        string: "http://127.0.0.1:8765/v1/workspaces/22222222-2222-4222-8222-222222222222/command-center"
                    )
            )
            #expect(request.httpMethod == "GET")
            #expect(request.timeoutInterval == 5)
            #expect(request.cachePolicy == .reloadIgnoringLocalAndRemoteCacheData)
            #expect(request.value(forHTTPHeaderField: "x-rsi-tenant-id") == overviewIdentity.tenantID.uuidString.lowercased())
            #expect(request.value(forHTTPHeaderField: "x-rsi-actor-id") == overviewIdentity.actorID.uuidString.lowercased())
            let traceID = try #require(request.value(forHTTPHeaderField: "x-rsi-trace-id"))
            let data = try overviewResponseData(traceID: traceID)
            return (data, try overviewHTTPResponse(for: request))
        }

        let overview = try await client.loadOverview()

        #expect(overview.context.tenantID == overviewIdentity.tenantID)
        #expect(overview.context.workspaceID == overviewIdentity.workspaceID)
        #expect(overview.context.actorID == overviewIdentity.actorID)
    }

    @Test
    func rejectsMismatchedContextAndOversizedResponse() async throws {
        let mismatch = WorkspaceOverviewClient(identity: overviewIdentity) { request in
            (try fixtureOverviewData(), try overviewHTTPResponse(for: request))
        }
        await #expect(throws: EngineClientError.incompatibleContract) {
            try await mismatch.loadOverview()
        }

        let oversized = WorkspaceOverviewClient(identity: overviewIdentity) { request in
            (
                Data(repeating: 0, count: WorkspaceOverviewClient.maximumResponseBytes + 1),
                try overviewHTTPResponse(for: request)
            )
        }
        await #expect(throws: EngineClientError.responseTooLarge) {
            try await oversized.loadOverview()
        }
    }

    @Test
    func preservesTransportCancellation() async {
        let client = WorkspaceOverviewClient(identity: overviewIdentity) { _ in
            throw URLError(.cancelled)
        }

        await #expect(throws: CancellationError.self) {
            try await client.loadOverview()
        }
    }
}

private let overviewIdentity = LocalWorkspaceIdentity(
    tenantID: UUID(uuidString: "11111111-1111-4111-8111-111111111111")!,
    workspaceID: UUID(uuidString: "22222222-2222-4222-8222-222222222222")!,
    actorID: UUID(uuidString: "33333333-3333-4333-8333-333333333333")!
)

private func overviewResponseData(traceID: String) throws -> Data {
    let fixture = try #require(String(data: fixtureOverviewData(), encoding: .utf8))
    return Data(
        fixture.replacingOccurrences(
            of: "44444444-4444-4444-8444-444444444444",
            with: traceID.lowercased()
        ).utf8
    )
}

private func overviewHTTPResponse(
    for request: URLRequest,
    statusCode: Int = 200
) throws -> HTTPURLResponse {
    try #require(
        HTTPURLResponse(
            url: request.url!,
            statusCode: statusCode,
            httpVersion: "HTTP/1.1",
            headerFields: ["Content-Type": "application/json"]
        )
    )
}
