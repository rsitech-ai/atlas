import Foundation
import Testing

@testable import RSIAtlasCore

@Suite(.serialized)
struct DocumentPublicationClientTests {
    @Test
    func sendsExactChunkIndexAndPublicationRoutes() async throws {
        let recorder = DocumentPublicationRequestRecorder()
        DocumentPublicationURLProtocol.install(recorder: recorder)
        defer { DocumentPublicationURLProtocol.reset() }

        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [DocumentPublicationURLProtocol.self]
        let identity = LocalWorkspaceIdentity(
            tenantID: UUID(uuidString: "11111111-1111-4111-8111-111111111111")!,
            workspaceID: UUID(uuidString: "22222222-2222-4222-8222-222222222222")!,
            actorID: UUID(uuidString: "33333333-3333-4333-8333-333333333333")!
        )
        let client = DocumentProcessingClient(
            identity: identity,
            configuration: LocalEngineConfiguration(
                mode: .loopbackTCP(baseURL: URL(string: "http://127.0.0.1:8765")!),
                tokenPath: URL(filePath: "/private/tmp/rsi-atlas-publication-client.token"),
                token: nil
            ),
            session: URLSession(configuration: configuration)
        )

        let chunkSets = try await client.startChunking(documentVersionID: publicationDocumentID)
        let staged = try await client.startIndexing(chunkSetID: publicationChunkSetID)
        let active = try await client.activatePublication(
            indexVersionID: publicationIndexVersionID
        )

        #expect(chunkSets.map(\.strategyID) == ["parent_child"])
        #expect(staged.status == "staging")
        #expect(active.status == "active")
        #expect(active.searchable)

        let requests = recorder.requests
        #expect(requests.count == 3)
        #expect(requests.allSatisfy { $0.method == "POST" })
        #expect(requests[0].absoluteURL.hasSuffix(
            "/v1/workspaces/\(identity.workspaceID.uuidString.lowercased())/canonical/\(publicationDocumentID)/chunking:start"
        ))
        #expect(requests[1].absoluteURL.hasSuffix(
            "/v1/workspaces/\(identity.workspaceID.uuidString.lowercased())/chunk-sets/\(publicationChunkSetID)/indexing:start"
        ))
        #expect(requests[2].absoluteURL.hasSuffix(
            "/v1/workspaces/\(identity.workspaceID.uuidString.lowercased())/index-versions/\(publicationIndexVersionID.uuidString.lowercased())/publication:activate"
        ))
        for request in requests {
            #expect(request.headers["x-rsi-tenant-id"] == identity.tenantID.uuidString.lowercased())
            #expect(request.headers["x-rsi-actor-id"] == identity.actorID.uuidString.lowercased())
            #expect(request.headers["accept"] == "application/json")
        }
    }
}

private struct RecordedDocumentPublicationRequest: Sendable {
    let method: String
    let absoluteURL: String
    let headers: [String: String]
}

private final class DocumentPublicationRequestRecorder: @unchecked Sendable {
    private let lock = NSLock()
    private var storage: [RecordedDocumentPublicationRequest] = []

    var requests: [RecordedDocumentPublicationRequest] {
        lock.withLock { storage }
    }

    func response(for request: URLRequest) throws -> Data {
        lock.withLock {
            storage.append(
                RecordedDocumentPublicationRequest(
                    method: request.httpMethod ?? "",
                    absoluteURL: request.url?.absoluteString ?? "",
                    headers: Dictionary(
                        uniqueKeysWithValues: (request.allHTTPHeaderFields ?? [:]).map {
                            ($0.key.lowercased(), $0.value)
                        }
                    )
                )
            )
        }
        if request.url?.absoluteString.contains("/chunking:start") == true {
            return Data(
                """
                [{
                  "document_version_id": "\(publicationDocumentID)",
                  "chunk_set_id": "\(publicationChunkSetID)",
                  "strategy_id": "parent_child",
                  "chunk_count": 6
                }]
                """.utf8
            )
        }
        let active = request.url?.absoluteString.contains("/publication:activate") == true
        return Data(
            """
            {
              "schema_version": "rsi-atlas.retrieval-index-summary.v1",
              "index_version_id": "\(publicationIndexVersionID.uuidString.lowercased())",
              "document_version_id": "\(publicationDocumentID)",
              "chunk_set_id": "\(publicationChunkSetID)",
              "status": "\(active ? "active" : "staging")",
              "dense_cardinality": 6,
              "lexical_cardinality": 6,
              "exact_identifier_cardinality": 3,
              "searchable": \(active),
              "development_fixture_embeddings": true
            }
            """.utf8
        )
    }
}

private final class DocumentPublicationURLProtocol: URLProtocol, @unchecked Sendable {
    private static let lock = NSLock()
    nonisolated(unsafe) private static var recorder: DocumentPublicationRequestRecorder?

    static func install(recorder: DocumentPublicationRequestRecorder) {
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
            let body = try recorder.response(for: request)
            let response = HTTPURLResponse(
                url: request.url!,
                statusCode: 200,
                httpVersion: "HTTP/1.1",
                headerFields: nil
            )!
            client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
            client?.urlProtocol(self, didLoad: body)
            client?.urlProtocolDidFinishLoading(self)
        } catch {
            client?.urlProtocol(self, didFailWithError: error)
        }
    }

    override func stopLoading() {}
}

private let publicationDocumentID = "canonical:" + String(repeating: "a", count: 64)
private let publicationChunkSetID = "chunkset:" + String(repeating: "b", count: 64)
private let publicationIndexVersionID = UUID(
    uuidString: "77777777-7777-4777-8777-777777777777"
)!
