import Foundation

public enum SubjectRelationshipEvidence: Sendable, Equatable {
    case empty
    case available([SubjectRelationship])
    case unavailable
}

public enum SubjectDocumentEvidence: Sendable, Equatable {
    case empty
    case available([SubjectDocumentBinding])
    case unavailable
}

public enum SubjectResearchEvidence: Sendable, Equatable {
    case empty
    case available([SubjectResearchRecord])
    case unavailable
}

public enum SubjectAlertEvidence: Sendable, Equatable {
    case empty
    case available([SubjectAlertRecord])
    case unavailable
}

public enum SubjectMarketEvidence: Sendable, Equatable {
    case empty
    case available([SubjectMarketRecord])
    case unavailable
}

public enum SubjectChainEvidence: Sendable, Equatable {
    case empty
    case available([SubjectChainRecord])
    case unavailable
}

public enum SubjectGovernanceEvidence: Sendable, Equatable {
    case empty
    case available([SubjectGovernanceRecord])
    case unavailable
}

public enum SubjectDevelopmentEvidence: Sendable, Equatable {
    case empty
    case available([SubjectDevelopmentRecord])
    case unavailable
}

public enum SubjectSpecialistEvidence: Sendable, Equatable {
    case empty
    case available([SubjectSpecialistAnalysisRecord])
    case unavailable
}

public enum SubjectClaimEvidence: Sendable, Equatable {
    case empty
    case available([SubjectClaimRecord])
    case unavailable
}

public enum SubjectContradictionEvidence: Sendable, Equatable {
    case empty
    case available([SubjectContradictionRecord])
    case unavailable
}

public struct SubjectRegistrySnapshot: Sendable, Equatable {
    public let subjects: [SubjectRecord]
    public let selectedSubjectID: String?
    public let relationships: SubjectRelationshipEvidence
    public let documents: SubjectDocumentEvidence
    public let research: SubjectResearchEvidence
    public let alerts: SubjectAlertEvidence
    public let market: SubjectMarketEvidence
    public let chain: SubjectChainEvidence
    public let governance: SubjectGovernanceEvidence
    public let development: SubjectDevelopmentEvidence
    public let tokenomics: SubjectSpecialistEvidence
    public let security: SubjectSpecialistEvidence
    public let treasury: SubjectSpecialistEvidence
    public let claims: SubjectClaimEvidence
    public let contradictions: SubjectContradictionEvidence

    public init(
        subjects: [SubjectRecord],
        selectedSubjectID: String?,
        relationships: SubjectRelationshipEvidence,
        documents: SubjectDocumentEvidence,
        research: SubjectResearchEvidence,
        alerts: SubjectAlertEvidence,
        market: SubjectMarketEvidence,
        chain: SubjectChainEvidence,
        governance: SubjectGovernanceEvidence = .unavailable,
        development: SubjectDevelopmentEvidence = .unavailable,
        tokenomics: SubjectSpecialistEvidence = .unavailable,
        security: SubjectSpecialistEvidence = .unavailable,
        treasury: SubjectSpecialistEvidence = .unavailable,
        claims: SubjectClaimEvidence,
        contradictions: SubjectContradictionEvidence
    ) {
        self.subjects = subjects
        self.selectedSubjectID = selectedSubjectID
        self.relationships = relationships
        self.documents = documents
        self.research = research
        self.alerts = alerts
        self.market = market
        self.chain = chain
        self.governance = governance
        self.development = development
        self.tokenomics = tokenomics
        self.security = security
        self.treasury = treasury
        self.claims = claims
        self.contradictions = contradictions
    }

    public var selectedSubject: SubjectRecord? {
        guard let selectedSubjectID else { return nil }
        return subjects.first { $0.subjectID == selectedSubjectID }
    }
}

public protocol SubjectRegistryLoading: Sendable {
    func loadRegistry(preferredSubjectID: String?) async throws -> SubjectRegistrySnapshot
}

public struct SubjectRegistryClient: SubjectRegistryLoading {
    public typealias DataLoader = @Sendable (URLRequest) async throws -> (Data, URLResponse)

    public static let maximumResponseBytes = 2_097_152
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

    public init(identity: LocalWorkspaceIdentity, dataLoader: @escaping DataLoader) {
        self.init(
            identity: identity,
            configuration: .resolve(environment: ["RSI_ATLAS_ALLOW_LOOPBACK_TCP": "1"]),
            dataLoader: dataLoader
        )
    }

    public func loadRegistry(preferredSubjectID: String?) async throws -> SubjectRegistrySnapshot {
        let subjects: [SubjectRecord] = try await load(
            path: "v1/workspaces/\(workspacePath)/subjects"
        )
        guard subjects.count <= 200,
              Set(subjects.map(\.subjectID)).count == subjects.count
        else {
            throw EngineClientError.incompatibleContract
        }
        guard !subjects.isEmpty else {
            return SubjectRegistrySnapshot(
                subjects: [],
                selectedSubjectID: nil,
                relationships: .empty,
                documents: .empty,
                research: .empty,
                alerts: .empty,
                market: .empty,
                chain: .empty,
                governance: .empty,
                development: .empty,
                tokenomics: .empty,
                security: .empty,
                treasury: .empty,
                claims: .empty,
                contradictions: .empty
            )
        }
        guard subjects.allSatisfy({ scoped($0.context) }) else {
            throw EngineClientError.incompatibleContract
        }
        let selectedID = preferredSubjectID.flatMap { preferred in
            subjects.contains(where: { $0.subjectID == preferred }) ? preferred : nil
        } ?? subjects[0].subjectID
        let relationships: SubjectRelationshipEvidence
        do {
            let records: [SubjectRelationship] = try await load(
                path: "v1/workspaces/\(workspacePath)/subjects/\(selectedID)/relationships"
            )
            guard records.allSatisfy({ scoped($0.context) }) else {
                throw EngineClientError.incompatibleContract
            }
            guard records.count <= 200,
                  Set(records.map(\.relationshipID)).count == records.count,
                  records.allSatisfy({
                      $0.sourceSubjectID == selectedID || $0.targetSubjectID == selectedID
                  })
            else {
                throw EngineClientError.incompatibleContract
            }
            relationships = records.isEmpty ? .empty : .available(records)
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            relationships = .unavailable
        }
        let documents: SubjectDocumentEvidence
        do {
            let records: [SubjectDocumentBinding] = try await load(
                path: "v1/workspaces/\(workspacePath)/subjects/\(selectedID)/documents"
            )
            guard records.count <= 200,
                  Set(records.map(\.bindingID)).count == records.count,
                  Set(records.map(\.documentVersionID)).count == records.count,
                  records.allSatisfy({ scoped($0.context) && $0.subjectID == selectedID })
            else {
                throw EngineClientError.incompatibleContract
            }
            documents = records.isEmpty ? .empty : .available(records)
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            documents = .unavailable
        }
        let research: SubjectResearchEvidence
        do {
            let records: [SubjectResearchRecord] = try await load(
                path: "v1/workspaces/\(workspacePath)/subjects/\(selectedID)/research"
            )
            guard records.count <= 200,
                  Set(records.map(\.workflowID)).count == records.count,
                  records.allSatisfy({ scoped($0.context) && $0.subjectID == selectedID })
            else {
                throw EngineClientError.incompatibleContract
            }
            research = records.isEmpty ? .empty : .available(records)
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            research = .unavailable
        }
        let alerts: SubjectAlertEvidence
        do {
            let records: [SubjectAlertRecord] = try await load(
                path: "v1/workspaces/\(workspacePath)/subjects/\(selectedID)/alerts"
            )
            guard records.count <= 200,
                  Set(records.map(\.alertID)).count == records.count,
                  records.allSatisfy({ scoped($0.context) && $0.subjectID == selectedID })
            else {
                throw EngineClientError.incompatibleContract
            }
            alerts = records.isEmpty ? .empty : .available(records)
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            alerts = .unavailable
        }
        let market: SubjectMarketEvidence
        do {
            let records: [SubjectMarketRecord] = try await load(
                path: "v1/workspaces/\(workspacePath)/subjects/\(selectedID)/market"
            )
            guard records.count <= 200,
                  Set(records.map(\.observationID)).count == records.count,
                  records.allSatisfy({ scoped($0.context) && $0.subjectID == selectedID })
            else {
                throw EngineClientError.incompatibleContract
            }
            market = records.isEmpty ? .empty : .available(records)
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            market = .unavailable
        }
        let chain: SubjectChainEvidence
        do {
            let records: [SubjectChainRecord] = try await load(
                path: "v1/workspaces/\(workspacePath)/subjects/\(selectedID)/chain"
            )
            guard records.count <= 200,
                  Set(records.map(\.observationID)).count == records.count,
                  records.allSatisfy({ scoped($0.context) && $0.subjectID == selectedID })
            else {
                throw EngineClientError.incompatibleContract
            }
            chain = records.isEmpty ? .empty : .available(records)
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            chain = .unavailable
        }
        let governance: SubjectGovernanceEvidence
        do {
            let records: [SubjectGovernanceRecord] = try await load(
                path: "v1/workspaces/\(workspacePath)/subjects/\(selectedID)/governance"
            )
            guard records.count <= 200,
                  Set(records.map(\.observationID)).count == records.count,
                  records.allSatisfy({ scoped($0.context) && $0.subjectID == selectedID })
            else {
                throw EngineClientError.incompatibleContract
            }
            governance = records.isEmpty ? .empty : .available(records)
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            governance = .unavailable
        }
        let development: SubjectDevelopmentEvidence
        do {
            let records: [SubjectDevelopmentRecord] = try await load(
                path: "v1/workspaces/\(workspacePath)/subjects/\(selectedID)/development"
            )
            guard records.count <= 200,
                  Set(records.map(\.observationID)).count == records.count,
                  records.allSatisfy({ scoped($0.context) && $0.subjectID == selectedID })
            else {
                throw EngineClientError.incompatibleContract
            }
            development = records.isEmpty ? .empty : .available(records)
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            development = .unavailable
        }
        let tokenomics = try await loadSpecialistEvidence(
            selectedID: selectedID,
            path: "tokenomics",
            expectedType: .tokenomics
        )
        let security = try await loadSpecialistEvidence(
            selectedID: selectedID,
            path: "security",
            expectedType: .security
        )
        let treasury = try await loadSpecialistEvidence(
            selectedID: selectedID,
            path: "treasury",
            expectedType: .treasury
        )
        let claims: SubjectClaimEvidence
        do {
            let records: [SubjectClaimRecord] = try await load(
                path: "v1/workspaces/\(workspacePath)/subjects/\(selectedID)/claims"
            )
            guard records.count <= 200,
                  Set(records.map(\.id)).count == records.count,
                  records.allSatisfy({ scoped($0.context) && $0.subjectID == selectedID })
            else {
                throw EngineClientError.incompatibleContract
            }
            claims = records.isEmpty ? .empty : .available(records)
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            claims = .unavailable
        }
        let contradictions: SubjectContradictionEvidence
        do {
            let records: [SubjectContradictionRecord] = try await load(
                path: "v1/workspaces/\(workspacePath)/subjects/\(selectedID)/contradictions"
            )
            guard records.count <= 200,
                  Set(records.map(\.id)).count == records.count,
                  records.allSatisfy({ scoped($0.context) && $0.subjectID == selectedID })
            else {
                throw EngineClientError.incompatibleContract
            }
            contradictions = records.isEmpty ? .empty : .available(records)
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            contradictions = .unavailable
        }
        return SubjectRegistrySnapshot(
            subjects: subjects,
            selectedSubjectID: selectedID,
            relationships: relationships,
            documents: documents,
            research: research,
            alerts: alerts,
            market: market,
            chain: chain,
            governance: governance,
            development: development,
            tokenomics: tokenomics,
            security: security,
            treasury: treasury,
            claims: claims,
            contradictions: contradictions
        )
    }

    private var workspacePath: String { identity.workspaceID.uuidString.lowercased() }

    private func scoped(_ context: WorkspaceCommandContext) -> Bool {
        context.tenantID == identity.tenantID && context.workspaceID == identity.workspaceID
    }

    private func loadSpecialistEvidence(
        selectedID: String,
        path: String,
        expectedType: SubjectSpecialistType
    ) async throws -> SubjectSpecialistEvidence {
        do {
            let records: [SubjectSpecialistAnalysisRecord] = try await load(
                path: "v1/workspaces/\(workspacePath)/subjects/\(selectedID)/\(path)"
            )
            guard records.count <= 200,
                  Set(records.map(\.id)).count == records.count,
                  records.allSatisfy({
                      scoped($0.context)
                          && $0.subjectID == selectedID
                          && $0.specialistType == expectedType
                  })
            else {
                throw EngineClientError.incompatibleContract
            }
            return records.isEmpty ? .empty : .available(records)
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            return .unavailable
        }
    }

    private func load<Value: Decodable>(path: String) async throws -> Value {
        var request = URLRequest(
            url: configuration.httpBaseURL.appending(path: path),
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
            UUID().uuidString.lowercased(),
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
        do {
            return try SubjectRecord.decoder.decode(Value.self, from: data)
        } catch is DecodingError {
            throw EngineClientError.incompatibleContract
        }
    }
}
