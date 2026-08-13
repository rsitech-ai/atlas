import Foundation
import Testing

@testable import RSIAtlasCore

struct SubjectRegistryClientTests {
    @Test
    func requestsExactScopedRoutesAndReturnsRelationshipEvidence() async throws {
        let client = SubjectRegistryClient(identity: subjectIdentity) { request in
            #expect(request.httpMethod == "GET")
            #expect(
                request.value(forHTTPHeaderField: "x-rsi-tenant-id")
                    == subjectIdentity.tenantID.uuidString.lowercased()
            )
            #expect(
                request.value(forHTTPHeaderField: "x-rsi-actor-id")
                    == subjectIdentity.actorID.uuidString.lowercased()
            )
            if request.url?.path.hasSuffix("/subjects") == true {
                return (try subjectFixtureData(), try subjectResponse(for: request))
            }
            if request.url?.path.hasSuffix("/documents") == true {
                return (subjectDocumentFixtureData(), try subjectResponse(for: request))
            }
            if request.url?.path.hasSuffix("/research") == true {
                return (subjectResearchFixtureData(), try subjectResponse(for: request))
            }
            if request.url?.path.hasSuffix("/alerts") == true {
                return (subjectAlertFixtureData(), try subjectResponse(for: request))
            }
            if request.url?.path.hasSuffix("/market") == true {
                return (subjectMarketFixtureData(), try subjectResponse(for: request))
            }
            if request.url?.path.hasSuffix("/chain") == true {
                return (subjectChainFixtureData(), try subjectResponse(for: request))
            }
            if request.url?.path.hasSuffix("/governance") == true {
                return (subjectGovernanceFixtureData(), try subjectResponse(for: request))
            }
            if request.url?.path.hasSuffix("/development") == true {
                return (subjectDevelopmentFixtureData(), try subjectResponse(for: request))
            }
            if request.url?.path.hasSuffix("/tokenomics") == true {
                return (subjectSpecialistAnalysisFixtureData(), try subjectResponse(for: request))
            }
            if request.url?.path.hasSuffix("/security") == true
                || request.url?.path.hasSuffix("/treasury") == true
            {
                return (Data("[]".utf8), try subjectResponse(for: request))
            }
            if request.url?.path.hasSuffix("/claims") == true {
                return (subjectClaimFixtureData(), try subjectResponse(for: request))
            }
            if request.url?.path.hasSuffix("/contradictions") == true {
                return (subjectContradictionFixtureData(), try subjectResponse(for: request))
            }
            #expect(
                request.url?.path.hasSuffix(
                    "/subjects/subject:55555555555545558555555555555555/relationships"
                ) == true
            )
            return (Data("[]".utf8), try subjectResponse(for: request))
        }

        let snapshot = try await client.loadRegistry(preferredSubjectID: nil)

        #expect(snapshot.subjects.count == 1)
        #expect(snapshot.selectedSubjectID == "subject:55555555555545558555555555555555")
        #expect(snapshot.relationships == .empty)
        guard case let .available(documents) = snapshot.documents else {
            Issue.record("Expected active subject document authority")
            return
        }
        #expect(documents.map(\.title) == ["Uniswap evidence"])
        guard case let .available(research) = snapshot.research else {
            Issue.record("Expected subject research authority")
            return
        }
        #expect(research.map(\.title) == ["Protocol risk review"])
        #expect(research.map(\.step) == [.awaitingHuman])
        guard case let .available(alerts) = snapshot.alerts else {
            Issue.record("Expected subject alert authority")
            return
        }
        #expect(alerts.map(\.status) == [.validated])
        #expect(alerts.map(\.severity) == [.high])
        guard case let .available(market) = snapshot.market else {
            Issue.record("Expected subject market authority")
            return
        }
        #expect(market.map(\.last) == ["64000.50"])
        guard case let .available(chain) = snapshot.chain else {
            Issue.record("Expected subject chain authority")
            return
        }
        #expect(chain.map(\.height) == [20_000_000])
        guard case let .available(governance) = snapshot.governance else {
            Issue.record("Expected subject governance authority")
            return
        }
        #expect(governance.map(\.proposalID) == ["prop-42"])
        #expect(governance.map(\.status) == [.executed])
        guard case let .available(development) = snapshot.development else {
            Issue.record("Expected subject development authority")
            return
        }
        #expect(development.map(\.repository) == ["rsi/atlas"])
        #expect(development.map(\.eventType) == [.release])
        guard case let .available(tokenomics) = snapshot.tokenomics else {
            Issue.record("Expected subject tokenomics authority")
            return
        }
        #expect(tokenomics.map(\.specialistType) == [.tokenomics])
        #expect(tokenomics.map(\.completionStatus) == [.partiallySupported])
        #expect(snapshot.security == .empty)
        #expect(snapshot.treasury == .empty)
        guard case let .available(claims) = snapshot.claims else {
            Issue.record("Expected subject claim authority")
            return
        }
        #expect(claims.map(\.statement) == ["Protocol fees increased after the upgrade."])
        guard case let .available(contradictions) = snapshot.contradictions else {
            Issue.record("Expected subject contradiction authority")
            return
        }
        #expect(contradictions.map(\.contradictoryChunkIDs.count) == [1])
    }

    @Test
    func rejectsMismatchedWorkspaceAndBoundsResponses() async {
        let mismatch = SubjectRegistryClient(identity: subjectIdentity) { request in
            let data = try subjectFixtureData().replacing(
                "22222222-2222-4222-8222-222222222222",
                with: "99999999-9999-4999-8999-999999999999"
            )
            return (data, try subjectResponse(for: request))
        }
        await #expect(throws: EngineClientError.incompatibleContract) {
            try await mismatch.loadRegistry(preferredSubjectID: nil)
        }

        let oversized = SubjectRegistryClient(identity: subjectIdentity) { request in
            (
                Data(repeating: 0, count: SubjectRegistryClient.maximumResponseBytes + 1),
                try subjectResponse(for: request)
            )
        }
        await #expect(throws: EngineClientError.responseTooLarge) {
            try await oversized.loadRegistry(preferredSubjectID: nil)
        }
    }

    @Test
    func relationshipFailureRemainsExplicitAndCancellationIsPreserved() async throws {
        let partial = SubjectRegistryClient(identity: subjectIdentity) { request in
            if request.url?.path.hasSuffix("/subjects") == true {
                return (try subjectFixtureData(), try subjectResponse(for: request))
            }
            return (Data(), try subjectResponse(for: request, statusCode: 503))
        }
        let snapshot = try await partial.loadRegistry(preferredSubjectID: nil)
        #expect(snapshot.relationships == .unavailable)
        #expect(snapshot.documents == .unavailable)
        #expect(snapshot.research == .unavailable)
        #expect(snapshot.alerts == .unavailable)
        #expect(snapshot.market == .unavailable)
        #expect(snapshot.chain == .unavailable)
        #expect(snapshot.governance == .unavailable)
        #expect(snapshot.development == .unavailable)
        #expect(snapshot.tokenomics == .unavailable)
        #expect(snapshot.security == .unavailable)
        #expect(snapshot.treasury == .unavailable)
        #expect(snapshot.claims == .unavailable)
        #expect(snapshot.contradictions == .unavailable)

        let cancelled = SubjectRegistryClient(identity: subjectIdentity) { _ in
            throw URLError(.cancelled)
        }
        await #expect(throws: CancellationError.self) {
            try await cancelled.loadRegistry(preferredSubjectID: nil)
        }
    }
}

private let subjectIdentity = LocalWorkspaceIdentity(
    tenantID: UUID(uuidString: "11111111-1111-4111-8111-111111111111")!,
    workspaceID: UUID(uuidString: "22222222-2222-4222-8222-222222222222")!,
    actorID: UUID(uuidString: "33333333-3333-4333-8333-333333333333")!
)

private func subjectResponse(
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

private extension Data {
    func replacing(_ target: String, with replacement: String) throws -> Data {
        let source = try #require(String(data: self, encoding: .utf8))
        return Data(source.replacingOccurrences(of: target, with: replacement).utf8)
    }
}
