import Foundation

public enum SubjectType: String, Codable, Sendable, Equatable, CaseIterable {
    case `protocol` = "protocol"
    case cryptoAsset = "crypto_asset"
    case blockchainNetwork = "blockchain_network"
    case organization
    case governanceSystem = "governance_system"
    case smartContract = "smart_contract"
    case solanaProgram = "solana_program"
    case bitcoinEntity = "bitcoin_entity"
    case walletOrTreasury = "wallet_or_treasury"
    case exchange
    case repository
    case market

    public var displayName: String {
        switch self {
        case .protocol: "Protocol"
        case .cryptoAsset: "Crypto Asset"
        case .blockchainNetwork: "Blockchain Network"
        case .organization: "Organization"
        case .governanceSystem: "Governance System"
        case .smartContract: "Smart Contract"
        case .solanaProgram: "Solana Program"
        case .bitcoinEntity: "Bitcoin Entity"
        case .walletOrTreasury: "Wallet / Treasury"
        case .exchange: "Exchange"
        case .repository: "Repository"
        case .market: "Market"
        }
    }
}

public enum SubjectResolutionDecision: String, Codable, Sendable, Equatable {
    case autoResolved = "auto_resolved"
    case analystConfirmed = "analyst_confirmed"
    case ambiguous
    case rejected
    case superseded

    public var displayName: String {
        switch self {
        case .autoResolved: "Auto-resolved"
        case .analystConfirmed: "Analyst confirmed"
        case .ambiguous: "Ambiguous"
        case .rejected: "Rejected"
        case .superseded: "Superseded"
        }
    }
}

public enum SubjectChainFamily: String, Codable, Sendable, Equatable {
    case bitcoin
    case evm
    case solana
}

public struct SubjectExternalIdentifier: Codable, Sendable, Equatable {
    public let namespace: String
    public let value: String

    private enum CodingKeys: String, CodingKey, CaseIterable {
        case namespace
        case value
    }

    public init(from decoder: Decoder) throws {
        try decoder.rejectUnknownKeys(allowed: CodingKeys.self)
        let container = try decoder.container(keyedBy: CodingKeys.self)
        namespace = try container.decode(String.self, forKey: .namespace)
        value = try container.decode(String.self, forKey: .value)
        guard subjectMatches(namespace, #"^[a-z][a-z0-9_-]{0,31}$"#),
              subjectMatches(value, #"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,255}$"#)
        else {
            throw subjectContractError(decoder, "External subject identifier is invalid")
        }
    }
}

public struct SubjectChainIdentifier: Codable, Sendable, Equatable {
    public let family: SubjectChainFamily
    public let network: String
    public let identifier: String

    private enum CodingKeys: String, CodingKey, CaseIterable {
        case family
        case network
        case identifier
    }

    public init(from decoder: Decoder) throws {
        try decoder.rejectUnknownKeys(allowed: CodingKeys.self)
        let container = try decoder.container(keyedBy: CodingKeys.self)
        family = try container.decode(SubjectChainFamily.self, forKey: .family)
        network = try container.decode(String.self, forKey: .network)
        identifier = try container.decode(String.self, forKey: .identifier)
        guard subjectMatches(network, #"^[a-z0-9][a-z0-9._-]{0,63}$"#) else {
            throw subjectContractError(decoder, "Subject chain network is invalid")
        }
        let validIdentifier = switch family {
        case .evm:
            subjectMatches(identifier, #"^0x[0-9a-f]{40}$"#)
        case .solana:
            subjectMatches(identifier, #"^[1-9A-HJ-NP-Za-km-z]{32,44}$"#)
        case .bitcoin:
            subjectMatches(identifier, #"^[A-Za-z0-9][A-Za-z0-9:_./-]{15,127}$"#)
        }
        guard validIdentifier else {
            throw subjectContractError(decoder, "Subject chain identifier is invalid")
        }
    }
}

public struct SubjectRecord: Codable, Sendable, Equatable, Identifiable {
    public let schemaVersion: String
    public let context: WorkspaceCommandContext
    public let subjectID: String
    public let subjectType: SubjectType
    public let canonicalName: String
    public let aliases: [String]
    public let externalIdentifiers: [SubjectExternalIdentifier]
    public let chainIdentifiers: [SubjectChainIdentifier]
    public let validFrom: Date
    public let validTo: Date?
    public let resolutionDecision: SubjectResolutionDecision
    public let resolutionConfidence: Double
    public let resolutionEvidenceRefs: [String]
    public let recordedAt: Date
    public let recordHash: String

    public var id: String { subjectID }

    private enum CodingKeys: String, CodingKey, CaseIterable {
        case schemaVersion = "schema_version"
        case context
        case subjectID = "subject_id"
        case subjectType = "subject_type"
        case canonicalName = "canonical_name"
        case aliases
        case externalIdentifiers = "external_identifiers"
        case chainIdentifiers = "chain_identifiers"
        case validFrom = "valid_from"
        case validTo = "valid_to"
        case resolutionDecision = "resolution_decision"
        case resolutionConfidence = "resolution_confidence"
        case resolutionEvidenceRefs = "resolution_evidence_refs"
        case recordedAt = "recorded_at"
        case recordHash = "record_hash"
    }

    public init(from decoder: Decoder) throws {
        try decoder.rejectUnknownKeys(allowed: CodingKeys.self)
        let container = try decoder.container(keyedBy: CodingKeys.self)
        schemaVersion = try container.decode(String.self, forKey: .schemaVersion)
        context = try container.decode(WorkspaceCommandContext.self, forKey: .context)
        subjectID = try container.decode(String.self, forKey: .subjectID)
        subjectType = try container.decode(SubjectType.self, forKey: .subjectType)
        canonicalName = try container.decode(String.self, forKey: .canonicalName)
        aliases = try container.decode([String].self, forKey: .aliases)
        externalIdentifiers = try container.decode(
            [SubjectExternalIdentifier].self,
            forKey: .externalIdentifiers
        )
        chainIdentifiers = try container.decode(
            [SubjectChainIdentifier].self,
            forKey: .chainIdentifiers
        )
        validFrom = try decodeSubjectUTCDate(container, forKey: .validFrom)
        validTo = try decodeSubjectUTCDateIfPresent(container, forKey: .validTo)
        resolutionDecision = try container.decode(
            SubjectResolutionDecision.self,
            forKey: .resolutionDecision
        )
        resolutionConfidence = try container.decode(Double.self, forKey: .resolutionConfidence)
        resolutionEvidenceRefs = try container.decode(
            [String].self,
            forKey: .resolutionEvidenceRefs
        )
        recordedAt = try decodeSubjectUTCDate(container, forKey: .recordedAt)
        recordHash = try container.decode(String.self, forKey: .recordHash)
        try validate(decoder)
    }

    public static var decoder: JSONDecoder { SystemStatus.decoder }

    private func validate(_ decoder: Decoder) throws {
        let aliasKeys = Set(aliases.map { $0.folding(options: [.caseInsensitive], locale: nil) })
        let canonicalKey = canonicalName.folding(options: [.caseInsensitive], locale: nil)
        let externalKeys = Set(externalIdentifiers.map { "\($0.namespace)\u{0}\($0.value)" })
        let chainKeys = Set(
            chainIdentifiers.map { "\($0.family.rawValue)\u{0}\($0.network)\u{0}\($0.identifier)" }
        )
        let requiredFamily: SubjectChainFamily? = switch subjectType {
        case .smartContract: .evm
        case .solanaProgram: .solana
        case .bitcoinEntity: .bitcoin
        default: nil
        }
        guard schemaVersion == "1.0.0",
              subjectMatches(subjectID, #"^subject:[0-9a-f]{32}$"#),
              subjectSafeText(canonicalName, maximumLength: 200),
              aliases.allSatisfy({ subjectSafeText($0, maximumLength: 200) }),
              aliases.count <= 64,
              aliasKeys.count == aliases.count,
              !aliasKeys.contains(canonicalKey),
              externalIdentifiers.count <= 64,
              externalKeys.count == externalIdentifiers.count,
              chainIdentifiers.count <= 64,
              chainKeys.count == chainIdentifiers.count,
              (0 ... 1).contains(resolutionConfidence),
              !resolutionEvidenceRefs.isEmpty,
              resolutionEvidenceRefs.count <= 64,
              resolutionEvidenceRefs.allSatisfy({
                  subjectMatches($0, #"^[a-z][a-z0-9_-]{0,31}:[0-9a-f]{64}$"#)
              }),
              Set(resolutionEvidenceRefs).count == resolutionEvidenceRefs.count,
              subjectMatches(recordHash, #"^sha256:[0-9a-f]{64}$"#),
              validTo == nil || validTo! >= validFrom,
              requiredFamily == nil
                || (!chainIdentifiers.isEmpty
                    && chainIdentifiers.allSatisfy({ $0.family == requiredFamily }))
        else {
            throw subjectContractError(decoder, "Subject record violates its contract")
        }
    }
}

public enum SubjectRelationshipType: String, Codable, Sendable, Equatable {
    case operatesOn = "operates_on"
    case issues
    case governedBy = "governed_by"
    case developedIn = "developed_in"
    case deployedAs = "deployed_as"
    case controlledBy = "controlled_by"
    case auditedIn = "audited_in"
    case competesWith = "competes_with"

    public var displayName: String {
        rawValue.replacingOccurrences(of: "_", with: " ").capitalized
    }
}

public struct SubjectRelationship: Codable, Sendable, Equatable, Identifiable {
    public let schemaVersion: String
    public let context: WorkspaceCommandContext
    public let relationshipID: String
    public let sourceSubjectID: String
    public let targetSubjectID: String
    public let relationshipType: SubjectRelationshipType
    public let validFrom: Date
    public let validTo: Date?
    public let resolutionConfidence: Double
    public let evidenceRefs: [String]
    public let recordedAt: Date

    public var id: String { relationshipID }

    private enum CodingKeys: String, CodingKey, CaseIterable {
        case schemaVersion = "schema_version"
        case context
        case relationshipID = "relationship_id"
        case sourceSubjectID = "source_subject_id"
        case targetSubjectID = "target_subject_id"
        case relationshipType = "relationship_type"
        case validFrom = "valid_from"
        case validTo = "valid_to"
        case resolutionConfidence = "resolution_confidence"
        case evidenceRefs = "evidence_refs"
        case recordedAt = "recorded_at"
    }

    public init(from decoder: Decoder) throws {
        try decoder.rejectUnknownKeys(allowed: CodingKeys.self)
        let container = try decoder.container(keyedBy: CodingKeys.self)
        schemaVersion = try container.decode(String.self, forKey: .schemaVersion)
        context = try container.decode(WorkspaceCommandContext.self, forKey: .context)
        relationshipID = try container.decode(String.self, forKey: .relationshipID)
        sourceSubjectID = try container.decode(String.self, forKey: .sourceSubjectID)
        targetSubjectID = try container.decode(String.self, forKey: .targetSubjectID)
        relationshipType = try container.decode(
            SubjectRelationshipType.self,
            forKey: .relationshipType
        )
        validFrom = try decodeSubjectUTCDate(container, forKey: .validFrom)
        validTo = try decodeSubjectUTCDateIfPresent(container, forKey: .validTo)
        resolutionConfidence = try container.decode(Double.self, forKey: .resolutionConfidence)
        evidenceRefs = try container.decode([String].self, forKey: .evidenceRefs)
        recordedAt = try decodeSubjectUTCDate(container, forKey: .recordedAt)
        guard schemaVersion == "1.0.0",
              subjectMatches(relationshipID, #"^subjectrel:[0-9a-f]{64}$"#),
              subjectMatches(sourceSubjectID, #"^subject:[0-9a-f]{32}$"#),
              subjectMatches(targetSubjectID, #"^subject:[0-9a-f]{32}$"#),
              sourceSubjectID != targetSubjectID,
              (0 ... 1).contains(resolutionConfidence),
              !evidenceRefs.isEmpty,
              evidenceRefs.count <= 64,
              Set(evidenceRefs).count == evidenceRefs.count,
              evidenceRefs.allSatisfy({
                  subjectMatches($0, #"^[a-z][a-z0-9_-]{0,31}:[0-9a-f]{64}$"#)
              }),
              validTo == nil || validTo! >= validFrom
        else {
            throw subjectContractError(decoder, "Subject relationship violates its contract")
        }
    }
}

public enum SubjectDocumentRole: String, Codable, Sendable, Equatable {
    case primary
    case supporting
    case mention

    public var displayName: String { rawValue.capitalized }
}

public struct SubjectDocumentBinding: Codable, Sendable, Equatable, Identifiable {
    public let schemaVersion: String
    public let context: WorkspaceCommandContext
    public let bindingID: String
    public let subjectID: String
    public let documentVersionID: String
    public let chunkSetID: String
    public let indexVersionID: UUID
    public let publicationID: String
    public let title: String
    public let sourceFilename: String?
    public let chunkCount: Int
    public let activatedAt: Date
    public let role: SubjectDocumentRole
    public let resolutionConfidence: Double
    public let evidenceRefs: [String]
    public let recordedAt: Date

    public var id: String { bindingID }

    private enum CodingKeys: String, CodingKey, CaseIterable {
        case schemaVersion = "schema_version"
        case context
        case bindingID = "binding_id"
        case subjectID = "subject_id"
        case documentVersionID = "document_version_id"
        case chunkSetID = "chunk_set_id"
        case indexVersionID = "index_version_id"
        case publicationID = "publication_id"
        case title
        case sourceFilename = "source_filename"
        case chunkCount = "chunk_count"
        case activatedAt = "activated_at"
        case role
        case resolutionConfidence = "resolution_confidence"
        case evidenceRefs = "evidence_refs"
        case recordedAt = "recorded_at"
    }

    public init(from decoder: Decoder) throws {
        try decoder.rejectUnknownKeys(allowed: CodingKeys.self)
        let container = try decoder.container(keyedBy: CodingKeys.self)
        schemaVersion = try container.decode(String.self, forKey: .schemaVersion)
        context = try container.decode(WorkspaceCommandContext.self, forKey: .context)
        bindingID = try container.decode(String.self, forKey: .bindingID)
        subjectID = try container.decode(String.self, forKey: .subjectID)
        documentVersionID = try container.decode(String.self, forKey: .documentVersionID)
        chunkSetID = try container.decode(String.self, forKey: .chunkSetID)
        indexVersionID = try container.decode(UUID.self, forKey: .indexVersionID)
        publicationID = try container.decode(String.self, forKey: .publicationID)
        title = try container.decode(String.self, forKey: .title)
        sourceFilename = try container.decodeIfPresent(String.self, forKey: .sourceFilename)
        chunkCount = try container.decode(Int.self, forKey: .chunkCount)
        activatedAt = try decodeSubjectUTCDate(container, forKey: .activatedAt)
        role = try container.decode(SubjectDocumentRole.self, forKey: .role)
        resolutionConfidence = try container.decode(Double.self, forKey: .resolutionConfidence)
        evidenceRefs = try container.decode([String].self, forKey: .evidenceRefs)
        recordedAt = try decodeSubjectUTCDate(container, forKey: .recordedAt)
        guard schemaVersion == "1.0.0",
              subjectMatches(bindingID, #"^subjectdoc:[0-9a-f]{64}$"#),
              subjectMatches(subjectID, #"^subject:[0-9a-f]{32}$"#),
              subjectMatches(documentVersionID, #"^canonical:[0-9a-f]{64}$"#),
              subjectMatches(chunkSetID, #"^chunkset:[0-9a-f]{64}$"#),
              subjectMatches(publicationID, #"^publication:[0-9a-f]{64}$"#),
              subjectSafeText(title, maximumLength: 200),
              sourceFilename.map({ subjectSafeText($0, maximumLength: 255) }) ?? true,
              (1 ... 1_000_000).contains(chunkCount),
              (0 ... 1).contains(resolutionConfidence),
              !evidenceRefs.isEmpty,
              evidenceRefs.count <= 64,
              Set(evidenceRefs).count == evidenceRefs.count,
              evidenceRefs.allSatisfy({
                  subjectMatches($0, #"^[a-z][a-z0-9_-]{0,31}:[0-9a-f]{64}$"#)
              })
        else {
            throw subjectContractError(decoder, "Subject document binding violates its contract")
        }
    }
}

public struct SubjectResearchRecord: Codable, Sendable, Equatable, Identifiable {
    public let schemaVersion: String
    public let context: WorkspaceCommandContext
    public let subjectID: String
    public let workflowID: UUID
    public let queryID: UUID
    public let title: String
    public let step: ResearchWorkflowStep
    public let reportID: String?
    public let updatedAt: Date
    public let documentVersionIDs: [String]

    public var id: UUID { workflowID }

    private enum CodingKeys: String, CodingKey, CaseIterable {
        case schemaVersion = "schema_version"
        case context
        case subjectID = "subject_id"
        case workflowID = "workflow_id"
        case queryID = "query_id"
        case title, step
        case reportID = "report_id"
        case updatedAt = "updated_at"
        case documentVersionIDs = "document_version_ids"
    }

    public init(from decoder: Decoder) throws {
        try decoder.rejectUnknownKeys(allowed: CodingKeys.self)
        let container = try decoder.container(keyedBy: CodingKeys.self)
        schemaVersion = try container.decode(String.self, forKey: .schemaVersion)
        context = try container.decode(WorkspaceCommandContext.self, forKey: .context)
        subjectID = try container.decode(String.self, forKey: .subjectID)
        workflowID = try container.decode(UUID.self, forKey: .workflowID)
        queryID = try container.decode(UUID.self, forKey: .queryID)
        title = try container.decode(String.self, forKey: .title)
        step = try container.decode(ResearchWorkflowStep.self, forKey: .step)
        reportID = try container.decodeIfPresent(String.self, forKey: .reportID)
        updatedAt = try decodeSubjectUTCDate(container, forKey: .updatedAt)
        documentVersionIDs = try container.decode([String].self, forKey: .documentVersionIDs)
        guard schemaVersion == "1.0.0",
              subjectMatches(subjectID, #"^subject:[0-9a-f]{32}$"#),
              subjectSafeText(title, maximumLength: 256),
              reportID.map({ subjectMatches($0, #"^report:[0-9a-f]{64}$"#) }) ?? true,
              documentVersionIDs.count <= 32,
              Set(documentVersionIDs).count == documentVersionIDs.count,
              documentVersionIDs.allSatisfy({
                  subjectMatches($0, #"^canonical:[0-9a-f]{64}$"#)
              })
        else {
            throw subjectContractError(decoder, "Subject research record violates its contract")
        }
    }
}

public enum SubjectReportOutcome: String, Codable, Sendable, Equatable {
    case draft
    case awaitAnalystReview = "await_analyst_review"
    case rejected
}

public enum SubjectReviewAction: String, Codable, Sendable, Equatable {
    case approve
    case approveWithQualification = "approve_with_qualification"
    case edit
    case requestMoreEvidence = "request_more_evidence"
    case reject
    case markUnresolved = "mark_unresolved"
    case supersedePreviousDecision = "supersede_previous_decision"

    public var displayName: String {
        rawValue.replacingOccurrences(of: "_", with: " ").capitalized
    }
}

public enum SubjectSpecialistType: String, Codable, Sendable, Equatable {
    case tokenomics
    case security
    case treasury

    public var displayName: String { rawValue.capitalized }
}

public struct SubjectSpecialistAnalysisRecord: Codable, Sendable, Equatable, Identifiable {
    public let schemaVersion: String
    public let context: WorkspaceCommandContext
    public let subjectID: String
    public let workflowID: UUID
    public let workflowStep: ResearchWorkflowStep
    public let findingID: String
    public let specialistType: SubjectSpecialistType
    public let answer: String
    public let completionStatus: ResearchFindingCompletionStatus
    public let confidence: Double
    public let supportingChunkIDs: [String]
    public let contradictoryChunkIDs: [String]
    public let assumptions: [String]
    public let uncertainties: [String]
    public let missingEvidence: [String]
    public let reportID: String
    public let reportVersion: Int
    public let reportOutcome: SubjectReportOutcome
    public let reviewAction: SubjectReviewAction?
    public let recordedAt: Date

    public var id: String { "\(workflowID.uuidString.lowercased()):\(findingID)" }

    private enum CodingKeys: String, CodingKey, CaseIterable {
        case schemaVersion = "schema_version"
        case context
        case subjectID = "subject_id"
        case workflowID = "workflow_id"
        case workflowStep = "workflow_step"
        case findingID = "finding_id"
        case specialistType = "specialist_type"
        case answer
        case completionStatus = "completion_status"
        case confidence
        case supportingChunkIDs = "supporting_chunk_ids"
        case contradictoryChunkIDs = "contradictory_chunk_ids"
        case assumptions, uncertainties
        case missingEvidence = "missing_evidence"
        case reportID = "report_id"
        case reportVersion = "report_version"
        case reportOutcome = "report_outcome"
        case reviewAction = "review_action"
        case recordedAt = "recorded_at"
    }

    public init(from decoder: Decoder) throws {
        try decoder.rejectUnknownKeys(allowed: CodingKeys.self)
        let container = try decoder.container(keyedBy: CodingKeys.self)
        schemaVersion = try container.decode(String.self, forKey: .schemaVersion)
        context = try container.decode(WorkspaceCommandContext.self, forKey: .context)
        subjectID = try container.decode(String.self, forKey: .subjectID)
        workflowID = try container.decode(UUID.self, forKey: .workflowID)
        workflowStep = try container.decode(ResearchWorkflowStep.self, forKey: .workflowStep)
        findingID = try container.decode(String.self, forKey: .findingID)
        specialistType = try container.decode(SubjectSpecialistType.self, forKey: .specialistType)
        answer = try container.decode(String.self, forKey: .answer)
        completionStatus = try container.decode(
            ResearchFindingCompletionStatus.self,
            forKey: .completionStatus
        )
        confidence = try container.decode(Double.self, forKey: .confidence)
        supportingChunkIDs = try container.decode([String].self, forKey: .supportingChunkIDs)
        contradictoryChunkIDs = try container.decode([String].self, forKey: .contradictoryChunkIDs)
        assumptions = try container.decode([String].self, forKey: .assumptions)
        uncertainties = try container.decode([String].self, forKey: .uncertainties)
        missingEvidence = try container.decode([String].self, forKey: .missingEvidence)
        reportID = try container.decode(String.self, forKey: .reportID)
        reportVersion = try container.decode(Int.self, forKey: .reportVersion)
        reportOutcome = try container.decode(SubjectReportOutcome.self, forKey: .reportOutcome)
        reviewAction = try container.decodeIfPresent(SubjectReviewAction.self, forKey: .reviewAction)
        recordedAt = try decodeSubjectUTCDate(container, forKey: .recordedAt)
        let explanationLists = [assumptions, uncertainties, missingEvidence]
        guard schemaVersion == "1.0.0",
              subjectMatches(subjectID, #"^subject:[0-9a-f]{32}$"#),
              subjectMatches(findingID, #"^finding:[0-9a-f]{64}$"#),
              subjectMatches(reportID, #"^report:[0-9a-f]{64}$"#),
              subjectSafeText(answer, maximumLength: 4_000),
              (0 ... 1).contains(confidence),
              (1 ... 10_000).contains(reportVersion),
              subjectEvidenceIDsAreValid(
                  supportingChunkIDs,
                  prefix: "chunk",
                  minimum: completionStatus == .supported ? 1 : 0,
                  maximum: 32
              ),
              subjectEvidenceIDsAreValid(
                  contradictoryChunkIDs,
                  prefix: "chunk",
                  minimum: 0,
                  maximum: 32
              ),
              explanationLists.allSatisfy({ values in
                  values.count <= 64 && values.allSatisfy({ value in
                      subjectSafeText(value, maximumLength: 1_000)
                  })
              })
        else {
            throw subjectContractError(decoder, "Subject specialist analysis violates its contract")
        }
    }
}

public struct SubjectClaimRecord: Codable, Sendable, Equatable, Identifiable {
    public let schemaVersion: String
    public let context: WorkspaceCommandContext
    public let subjectID: String
    public let workflowID: UUID
    public let workflowStep: ResearchWorkflowStep
    public let reportID: String
    public let reportVersion: Int
    public let reportOutcome: SubjectReportOutcome
    public let assertionID: String
    public let statement: String
    public let isInterpretation: Bool
    public let confidence: Double
    public let supportingChunkIDs: [String]
    public let directSupportCitationIDs: [String]
    public let contradictoryChunkIDs: [String]
    public let contradictionCitationIDs: [String]
    public let reviewAction: SubjectReviewAction?
    public let recordedAt: Date

    public var id: String { "\(workflowID.uuidString.lowercased()):\(reportID):\(assertionID)" }

    private enum CodingKeys: String, CodingKey, CaseIterable {
        case schemaVersion = "schema_version"
        case context
        case subjectID = "subject_id"
        case workflowID = "workflow_id"
        case workflowStep = "workflow_step"
        case reportID = "report_id"
        case reportVersion = "report_version"
        case reportOutcome = "report_outcome"
        case assertionID = "assertion_id"
        case statement
        case isInterpretation = "is_interpretation"
        case confidence
        case supportingChunkIDs = "supporting_chunk_ids"
        case directSupportCitationIDs = "direct_support_citation_ids"
        case contradictoryChunkIDs = "contradictory_chunk_ids"
        case contradictionCitationIDs = "contradiction_citation_ids"
        case reviewAction = "review_action"
        case recordedAt = "recorded_at"
    }

    public init(from decoder: Decoder) throws {
        try decoder.rejectUnknownKeys(allowed: CodingKeys.self)
        let container = try decoder.container(keyedBy: CodingKeys.self)
        schemaVersion = try container.decode(String.self, forKey: .schemaVersion)
        context = try container.decode(WorkspaceCommandContext.self, forKey: .context)
        subjectID = try container.decode(String.self, forKey: .subjectID)
        workflowID = try container.decode(UUID.self, forKey: .workflowID)
        workflowStep = try container.decode(ResearchWorkflowStep.self, forKey: .workflowStep)
        reportID = try container.decode(String.self, forKey: .reportID)
        reportVersion = try container.decode(Int.self, forKey: .reportVersion)
        reportOutcome = try container.decode(SubjectReportOutcome.self, forKey: .reportOutcome)
        assertionID = try container.decode(String.self, forKey: .assertionID)
        statement = try container.decode(String.self, forKey: .statement)
        isInterpretation = try container.decode(Bool.self, forKey: .isInterpretation)
        confidence = try container.decode(Double.self, forKey: .confidence)
        supportingChunkIDs = try container.decode([String].self, forKey: .supportingChunkIDs)
        directSupportCitationIDs = try container.decode(
            [String].self,
            forKey: .directSupportCitationIDs
        )
        contradictoryChunkIDs = try container.decode([String].self, forKey: .contradictoryChunkIDs)
        contradictionCitationIDs = try container.decode(
            [String].self,
            forKey: .contradictionCitationIDs
        )
        reviewAction = try container.decodeIfPresent(SubjectReviewAction.self, forKey: .reviewAction)
        recordedAt = try decodeSubjectUTCDate(container, forKey: .recordedAt)
        guard schemaVersion == "1.0.0",
              subjectMatches(subjectID, #"^subject:[0-9a-f]{32}$"#),
              subjectMatches(reportID, #"^report:[0-9a-f]{64}$"#),
              subjectMatches(assertionID, #"^assertion:[0-9a-f]{64}$"#),
              (1 ... 10_000).contains(reportVersion),
              subjectSafeText(statement, maximumLength: 2_000),
              (0 ... 1).contains(confidence),
              subjectEvidenceIDsAreValid(supportingChunkIDs, prefix: "chunk", minimum: 1, maximum: 32),
              subjectEvidenceIDsAreValid(
                  directSupportCitationIDs,
                  prefix: "citation",
                  minimum: 1,
                  maximum: 256
              ),
              subjectEvidenceIDsAreValid(
                  contradictoryChunkIDs,
                  prefix: "chunk",
                  minimum: 0,
                  maximum: 32
              ),
              subjectEvidenceIDsAreValid(
                  contradictionCitationIDs,
                  prefix: "citation",
                  minimum: 0,
                  maximum: 256
              )
        else {
            throw subjectContractError(decoder, "Subject claim record violates its contract")
        }
    }
}

public struct SubjectContradictionRecord: Codable, Sendable, Equatable, Identifiable {
    public let schemaVersion: String
    public let context: WorkspaceCommandContext
    public let subjectID: String
    public let workflowID: UUID
    public let workflowStep: ResearchWorkflowStep
    public let reportID: String
    public let reportVersion: Int
    public let reportOutcome: SubjectReportOutcome
    public let assertionID: String
    public let statement: String
    public let isInterpretation: Bool
    public let confidence: Double
    public let supportingChunkIDs: [String]
    public let contradictoryChunkIDs: [String]
    public let contradictionCitationIDs: [String]
    public let reviewAction: SubjectReviewAction?
    public let recordedAt: Date

    public var id: String { "\(workflowID.uuidString.lowercased()):\(reportID):\(assertionID)" }

    private enum CodingKeys: String, CodingKey, CaseIterable {
        case schemaVersion = "schema_version"
        case context
        case subjectID = "subject_id"
        case workflowID = "workflow_id"
        case workflowStep = "workflow_step"
        case reportID = "report_id"
        case reportVersion = "report_version"
        case reportOutcome = "report_outcome"
        case assertionID = "assertion_id"
        case statement
        case isInterpretation = "is_interpretation"
        case confidence
        case supportingChunkIDs = "supporting_chunk_ids"
        case contradictoryChunkIDs = "contradictory_chunk_ids"
        case contradictionCitationIDs = "contradiction_citation_ids"
        case reviewAction = "review_action"
        case recordedAt = "recorded_at"
    }

    public init(from decoder: Decoder) throws {
        try decoder.rejectUnknownKeys(allowed: CodingKeys.self)
        let container = try decoder.container(keyedBy: CodingKeys.self)
        schemaVersion = try container.decode(String.self, forKey: .schemaVersion)
        context = try container.decode(WorkspaceCommandContext.self, forKey: .context)
        subjectID = try container.decode(String.self, forKey: .subjectID)
        workflowID = try container.decode(UUID.self, forKey: .workflowID)
        workflowStep = try container.decode(ResearchWorkflowStep.self, forKey: .workflowStep)
        reportID = try container.decode(String.self, forKey: .reportID)
        reportVersion = try container.decode(Int.self, forKey: .reportVersion)
        reportOutcome = try container.decode(SubjectReportOutcome.self, forKey: .reportOutcome)
        assertionID = try container.decode(String.self, forKey: .assertionID)
        statement = try container.decode(String.self, forKey: .statement)
        isInterpretation = try container.decode(Bool.self, forKey: .isInterpretation)
        confidence = try container.decode(Double.self, forKey: .confidence)
        supportingChunkIDs = try container.decode([String].self, forKey: .supportingChunkIDs)
        contradictoryChunkIDs = try container.decode([String].self, forKey: .contradictoryChunkIDs)
        contradictionCitationIDs = try container.decode(
            [String].self,
            forKey: .contradictionCitationIDs
        )
        reviewAction = try container.decodeIfPresent(SubjectReviewAction.self, forKey: .reviewAction)
        recordedAt = try decodeSubjectUTCDate(container, forKey: .recordedAt)
        guard schemaVersion == "1.0.0",
              subjectMatches(subjectID, #"^subject:[0-9a-f]{32}$"#),
              subjectMatches(reportID, #"^report:[0-9a-f]{64}$"#),
              subjectMatches(assertionID, #"^assertion:[0-9a-f]{64}$"#),
              (1 ... 10_000).contains(reportVersion),
              subjectSafeText(statement, maximumLength: 2_000),
              (0 ... 1).contains(confidence),
              subjectEvidenceIDsAreValid(supportingChunkIDs, prefix: "chunk", minimum: 1, maximum: 32),
              subjectEvidenceIDsAreValid(
                  contradictoryChunkIDs,
                  prefix: "chunk",
                  minimum: 1,
                  maximum: 32
              ),
              subjectEvidenceIDsAreValid(
                  contradictionCitationIDs,
                  prefix: "citation",
                  minimum: 0,
                  maximum: 256
              )
        else {
            throw subjectContractError(
                decoder,
                "Subject contradiction record violates its contract"
            )
        }
    }
}

public enum SubjectAlertSeverity: String, Codable, Sendable, Equatable {
    case recordOnly = "record_only"
    case low
    case medium
    case high
    case critical
    case requiresMoreEvidence = "requires_more_evidence"

    public var displayName: String {
        rawValue.replacingOccurrences(of: "_", with: " ").capitalized
    }
}

public enum SubjectAlertStatus: String, Codable, Sendable, Equatable {
    case detected
    case triaging
    case validated
    case awaitingReview = "awaiting_review"
    case published
    case acknowledged
    case investigating
    case resolved
    case dismissed
    case superseded

    public var displayName: String {
        rawValue.replacingOccurrences(of: "_", with: " ").capitalized
    }
}

public struct SubjectAlertRecord: Codable, Sendable, Equatable, Identifiable {
    public let schemaVersion: String
    public let context: WorkspaceCommandContext
    public let subjectID: String
    public let sourceSubjectID: String
    public let alertID: String
    public let ruleID: String
    public let severity: SubjectAlertSeverity
    public let status: SubjectAlertStatus
    public let detectedAt: Date
    public let eventTime: Date
    public let changeSummary: String
    public let affectedReportIDs: [String]

    public var id: String { alertID }

    private enum CodingKeys: String, CodingKey, CaseIterable {
        case schemaVersion = "schema_version"
        case context
        case subjectID = "subject_id"
        case sourceSubjectID = "source_subject_id"
        case alertID = "alert_id"
        case ruleID = "rule_id"
        case severity, status
        case detectedAt = "detected_at"
        case eventTime = "event_time"
        case changeSummary = "change_summary"
        case affectedReportIDs = "affected_report_ids"
    }

    public init(from decoder: Decoder) throws {
        try decoder.rejectUnknownKeys(allowed: CodingKeys.self)
        let container = try decoder.container(keyedBy: CodingKeys.self)
        schemaVersion = try container.decode(String.self, forKey: .schemaVersion)
        context = try container.decode(WorkspaceCommandContext.self, forKey: .context)
        subjectID = try container.decode(String.self, forKey: .subjectID)
        sourceSubjectID = try container.decode(String.self, forKey: .sourceSubjectID)
        alertID = try container.decode(String.self, forKey: .alertID)
        ruleID = try container.decode(String.self, forKey: .ruleID)
        severity = try container.decode(SubjectAlertSeverity.self, forKey: .severity)
        status = try container.decode(SubjectAlertStatus.self, forKey: .status)
        detectedAt = try decodeSubjectUTCDate(container, forKey: .detectedAt)
        eventTime = try decodeSubjectUTCDate(container, forKey: .eventTime)
        changeSummary = try container.decode(String.self, forKey: .changeSummary)
        affectedReportIDs = try container.decode([String].self, forKey: .affectedReportIDs)
        guard schemaVersion == "1.0.0",
              subjectMatches(subjectID, #"^subject:[0-9a-f]{32}$"#),
              subjectMatches(sourceSubjectID, #"^[a-z0-9][a-z0-9:_./-]{0,127}$"#),
              subjectMatches(alertID, #"^alert:[0-9a-f]{64}$"#),
              subjectMatches(ruleID, #"^rule:[a-z0-9][a-z0-9._-]{0,63}$"#),
              subjectSafeText(changeSummary, maximumLength: 512),
              affectedReportIDs.count <= 64,
              Set(affectedReportIDs).count == affectedReportIDs.count,
              affectedReportIDs.allSatisfy({ subjectMatches($0, #"^report:[0-9a-f]{64}$"#) })
        else {
            throw subjectContractError(decoder, "Subject alert record violates its contract")
        }
    }
}

public enum SubjectObservationType: String, Codable, Sendable, Equatable {
    case bitcoinBlock = "bitcoin_block"
    case evmBlock = "evm_block"
    case solanaSlot = "solana_slot"
    case marketTick = "market_tick"
    case governanceProposal = "governance_proposal"
    case githubRelease = "github_release"
}

public enum SubjectObservationSourceFamily: String, Codable, Sendable, Equatable {
    case bitcoin
    case evm
    case solana
    case market
    case governance
    case github
}

public enum SubjectObservationQuality: String, Codable, Sendable, Equatable {
    case valid
    case quarantined
    case conflicted
    case orphaned
    case stale

    public var displayName: String { rawValue.capitalized }
}

public enum SubjectProviderQuality: String, Codable, Sendable, Equatable {
    case singleSource = "single_source"
    case crossVerified = "cross_verified"
    case degraded
    case conflicted
    case unavailable
    case invalid

    public var displayName: String {
        rawValue.replacingOccurrences(of: "_", with: " ").capitalized
    }
}

public enum SubjectChainFinality: String, Codable, Sendable, Equatable {
    case observed
    case provisional
    case safe
    case finalized
    case orphaned
    case processed
    case confirmed
    case invalidated

    public var displayName: String { rawValue.capitalized }
}

public enum SubjectChainMeasurementName: String, Codable, Sendable, Equatable {
    case feeRateSatVB = "fee_rate_sat_vb"
    case gasUsed = "gas_used"
    case feeLamports = "fee_lamports"

    public var displayName: String {
        switch self {
        case .feeRateSatVB: "Fee rate"
        case .gasUsed: "Gas used"
        case .feeLamports: "Fee"
        }
    }
}

public struct SubjectMarketRecord: Codable, Sendable, Equatable, Identifiable {
    public let schemaVersion: String
    public let context: WorkspaceCommandContext
    public let subjectID: String
    public let sourceSubjectID: String
    public let observationID: String
    public let observationType: SubjectObservationType
    public let sourceFamily: SubjectObservationSourceFamily
    public let quality: SubjectObservationQuality
    public let providerQuality: SubjectProviderQuality
    public let eventTime: Date
    public let availableTime: Date
    public let venue: String
    public let venueSymbol: String
    public let base: String
    public let quote: String
    public let instrumentType: String
    public let sequence: Int
    public let bid: String
    public let ask: String
    public let last: String

    public var id: String { observationID }

    private enum CodingKeys: String, CodingKey, CaseIterable {
        case schemaVersion = "schema_version"
        case context
        case subjectID = "subject_id"
        case sourceSubjectID = "source_subject_id"
        case observationID = "observation_id"
        case observationType = "observation_type"
        case sourceFamily = "source_family"
        case quality
        case providerQuality = "provider_quality"
        case eventTime = "event_time"
        case availableTime = "available_time"
        case venue
        case venueSymbol = "venue_symbol"
        case base, quote
        case instrumentType = "instrument_type"
        case sequence, bid, ask, last
    }

    public init(from decoder: Decoder) throws {
        try decoder.rejectUnknownKeys(allowed: CodingKeys.self)
        let container = try decoder.container(keyedBy: CodingKeys.self)
        schemaVersion = try container.decode(String.self, forKey: .schemaVersion)
        context = try container.decode(WorkspaceCommandContext.self, forKey: .context)
        subjectID = try container.decode(String.self, forKey: .subjectID)
        sourceSubjectID = try container.decode(String.self, forKey: .sourceSubjectID)
        observationID = try container.decode(String.self, forKey: .observationID)
        observationType = try container.decode(SubjectObservationType.self, forKey: .observationType)
        sourceFamily = try container.decode(SubjectObservationSourceFamily.self, forKey: .sourceFamily)
        quality = try container.decode(SubjectObservationQuality.self, forKey: .quality)
        providerQuality = try container.decode(SubjectProviderQuality.self, forKey: .providerQuality)
        eventTime = try decodeSubjectUTCDate(container, forKey: .eventTime)
        availableTime = try decodeSubjectUTCDate(container, forKey: .availableTime)
        venue = try container.decode(String.self, forKey: .venue)
        venueSymbol = try container.decode(String.self, forKey: .venueSymbol)
        base = try container.decode(String.self, forKey: .base)
        quote = try container.decode(String.self, forKey: .quote)
        instrumentType = try container.decode(String.self, forKey: .instrumentType)
        sequence = try container.decode(Int.self, forKey: .sequence)
        bid = try container.decode(String.self, forKey: .bid)
        ask = try container.decode(String.self, forKey: .ask)
        last = try container.decode(String.self, forKey: .last)
        guard let bidValue = Decimal(string: bid, locale: Locale(identifier: "en_US_POSIX")),
              let askValue = Decimal(string: ask, locale: Locale(identifier: "en_US_POSIX")),
              schemaVersion == "1.0.0",
              subjectMatches(subjectID, #"^subject:[0-9a-f]{32}$"#),
              subjectMatches(sourceSubjectID, #"^[a-z0-9][a-z0-9:_./-]{0,127}$"#),
              subjectMatches(observationID, #"^observation:[0-9a-f]{64}$"#),
              observationType == .marketTick,
              sourceFamily == .market,
              subjectSafeText(venue, maximumLength: 64),
              subjectSafeText(venueSymbol, maximumLength: 64),
              subjectMatches(base, #"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$"#),
              subjectMatches(quote, #"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$"#),
              subjectMatches(instrumentType, #"^(spot|perpetual|future|option|dex_pool|wrapped|synthetic)$"#),
              sequence >= 0,
              subjectPositiveDecimal(bid),
              subjectPositiveDecimal(ask),
              subjectPositiveDecimal(last),
              bidValue < askValue,
              availableTime >= eventTime
        else {
            throw subjectContractError(decoder, "Subject market record violates its contract")
        }
    }
}

public struct SubjectChainRecord: Codable, Sendable, Equatable, Identifiable {
    public let schemaVersion: String
    public let context: WorkspaceCommandContext
    public let subjectID: String
    public let sourceSubjectID: String
    public let observationID: String
    public let observationType: SubjectObservationType
    public let sourceFamily: SubjectObservationSourceFamily
    public let quality: SubjectObservationQuality
    public let providerQuality: SubjectProviderQuality
    public let eventTime: Date
    public let availableTime: Date
    public let finality: SubjectChainFinality?
    public let network: String
    public let height: Int
    public let blockReference: String
    public let transactionCount: Int
    public let measurementName: SubjectChainMeasurementName
    public let measurementValue: String

    public var id: String { observationID }

    private enum CodingKeys: String, CodingKey, CaseIterable {
        case schemaVersion = "schema_version"
        case context
        case subjectID = "subject_id"
        case sourceSubjectID = "source_subject_id"
        case observationID = "observation_id"
        case observationType = "observation_type"
        case sourceFamily = "source_family"
        case quality
        case providerQuality = "provider_quality"
        case eventTime = "event_time"
        case availableTime = "available_time"
        case finality, network, height
        case blockReference = "block_reference"
        case transactionCount = "transaction_count"
        case measurementName = "measurement_name"
        case measurementValue = "measurement_value"
    }

    public init(from decoder: Decoder) throws {
        try decoder.rejectUnknownKeys(allowed: CodingKeys.self)
        let container = try decoder.container(keyedBy: CodingKeys.self)
        schemaVersion = try container.decode(String.self, forKey: .schemaVersion)
        context = try container.decode(WorkspaceCommandContext.self, forKey: .context)
        subjectID = try container.decode(String.self, forKey: .subjectID)
        sourceSubjectID = try container.decode(String.self, forKey: .sourceSubjectID)
        observationID = try container.decode(String.self, forKey: .observationID)
        observationType = try container.decode(SubjectObservationType.self, forKey: .observationType)
        sourceFamily = try container.decode(SubjectObservationSourceFamily.self, forKey: .sourceFamily)
        quality = try container.decode(SubjectObservationQuality.self, forKey: .quality)
        providerQuality = try container.decode(SubjectProviderQuality.self, forKey: .providerQuality)
        eventTime = try decodeSubjectUTCDate(container, forKey: .eventTime)
        availableTime = try decodeSubjectUTCDate(container, forKey: .availableTime)
        finality = try container.decodeIfPresent(SubjectChainFinality.self, forKey: .finality)
        network = try container.decode(String.self, forKey: .network)
        height = try container.decode(Int.self, forKey: .height)
        blockReference = try container.decode(String.self, forKey: .blockReference)
        transactionCount = try container.decode(Int.self, forKey: .transactionCount)
        measurementName = try container.decode(SubjectChainMeasurementName.self, forKey: .measurementName)
        measurementValue = try container.decode(String.self, forKey: .measurementValue)
        let typeMatchesFamily = switch (observationType, sourceFamily) {
        case (.bitcoinBlock, .bitcoin), (.evmBlock, .evm), (.solanaSlot, .solana): true
        default: false
        }
        let measurementMatchesType = switch (observationType, measurementName) {
        case (.bitcoinBlock, .feeRateSatVB), (.evmBlock, .gasUsed), (.solanaSlot, .feeLamports): true
        default: false
        }
        let referenceMatchesType = switch observationType {
        case .bitcoinBlock:
            subjectMatches(blockReference, #"^[0-9a-f]{64}$"#)
                && subjectMatches(network, #"^(mainnet|testnet|regtest|signet)$"#)
        case .evmBlock:
            subjectMatches(blockReference, #"^0x[0-9a-f]{64}$"#)
                && subjectMatches(network, #"^evm:[1-9][0-9]*$"#)
        case .solanaSlot:
            subjectMatches(blockReference, #"^[1-9A-HJ-NP-Za-km-z]{32,88}$"#)
                && subjectMatches(network, #"^[a-z][a-z0-9_-]{0,31}$"#)
        case .marketTick, .governanceProposal, .githubRelease:
            false
        }
        guard schemaVersion == "1.0.0",
              subjectMatches(subjectID, #"^subject:[0-9a-f]{32}$"#),
              subjectMatches(sourceSubjectID, #"^[a-z0-9][a-z0-9:_./-]{0,127}$"#),
              subjectMatches(observationID, #"^observation:[0-9a-f]{64}$"#),
              typeMatchesFamily,
              measurementMatchesType,
              referenceMatchesType,
              height >= 0,
              transactionCount >= 0,
              subjectNonnegativeDecimal(measurementValue),
              availableTime >= eventTime
        else {
            throw subjectContractError(decoder, "Subject chain record violates its contract")
        }
    }
}

public enum SubjectGovernanceStatus: String, Codable, Sendable, Equatable {
    case draft
    case active
    case passed
    case failed
    case executed
    case cancelled
    case vetoed

    public var displayName: String { rawValue.capitalized }
}

public struct SubjectGovernanceRecord: Codable, Sendable, Equatable, Identifiable {
    public let schemaVersion: String
    public let context: WorkspaceCommandContext
    public let subjectID: String
    public let sourceSubjectID: String
    public let observationID: String
    public let observationType: SubjectObservationType
    public let sourceFamily: SubjectObservationSourceFamily
    public let quality: SubjectObservationQuality
    public let providerQuality: SubjectProviderQuality
    public let eventTime: Date
    public let availableTime: Date
    public let proposalID: String
    public let onChainExecutionID: String?
    public let offChainDiscussionID: String?
    public let status: SubjectGovernanceStatus
    public let quorumReached: Bool
    public let participationBPS: Int

    public var id: String { observationID }

    private enum CodingKeys: String, CodingKey, CaseIterable {
        case schemaVersion = "schema_version"
        case context
        case subjectID = "subject_id"
        case sourceSubjectID = "source_subject_id"
        case observationID = "observation_id"
        case observationType = "observation_type"
        case sourceFamily = "source_family"
        case quality
        case providerQuality = "provider_quality"
        case eventTime = "event_time"
        case availableTime = "available_time"
        case proposalID = "proposal_id"
        case onChainExecutionID = "on_chain_execution_id"
        case offChainDiscussionID = "off_chain_discussion_id"
        case status
        case quorumReached = "quorum_reached"
        case participationBPS = "participation_bps"
    }

    public init(from decoder: Decoder) throws {
        try decoder.rejectUnknownKeys(allowed: CodingKeys.self)
        let container = try decoder.container(keyedBy: CodingKeys.self)
        schemaVersion = try container.decode(String.self, forKey: .schemaVersion)
        context = try container.decode(WorkspaceCommandContext.self, forKey: .context)
        subjectID = try container.decode(String.self, forKey: .subjectID)
        sourceSubjectID = try container.decode(String.self, forKey: .sourceSubjectID)
        observationID = try container.decode(String.self, forKey: .observationID)
        observationType = try container.decode(SubjectObservationType.self, forKey: .observationType)
        sourceFamily = try container.decode(SubjectObservationSourceFamily.self, forKey: .sourceFamily)
        quality = try container.decode(SubjectObservationQuality.self, forKey: .quality)
        providerQuality = try container.decode(SubjectProviderQuality.self, forKey: .providerQuality)
        eventTime = try decodeSubjectUTCDate(container, forKey: .eventTime)
        availableTime = try decodeSubjectUTCDate(container, forKey: .availableTime)
        proposalID = try container.decode(String.self, forKey: .proposalID)
        onChainExecutionID = try container.decodeIfPresent(String.self, forKey: .onChainExecutionID)
        offChainDiscussionID = try container.decodeIfPresent(
            String.self,
            forKey: .offChainDiscussionID
        )
        status = try container.decode(SubjectGovernanceStatus.self, forKey: .status)
        quorumReached = try container.decode(Bool.self, forKey: .quorumReached)
        participationBPS = try container.decode(Int.self, forKey: .participationBPS)
        guard schemaVersion == "1.0.0",
              subjectMatches(subjectID, #"^subject:[0-9a-f]{32}$"#),
              subjectMatches(sourceSubjectID, #"^[a-z0-9][a-z0-9:_./-]{0,127}$"#),
              subjectMatches(observationID, #"^observation:[0-9a-f]{64}$"#),
              observationType == .governanceProposal,
              sourceFamily == .governance,
              subjectSafeText(proposalID, maximumLength: 128),
              onChainExecutionID.map({ subjectSafeText($0, maximumLength: 128) }) ?? true,
              offChainDiscussionID.map({ subjectSafeText($0, maximumLength: 128) }) ?? true,
              status != .executed || onChainExecutionID != nil,
              (0 ... 10_000).contains(participationBPS),
              availableTime >= eventTime
        else {
            throw subjectContractError(decoder, "Subject governance record violates its contract")
        }
    }
}

public enum SubjectDevelopmentEventType: String, Codable, Sendable, Equatable {
    case commit
    case tag
    case release
    case pullRequest = "pull_request"
    case issue
    case advisory
    case workflow

    public var displayName: String {
        rawValue.replacingOccurrences(of: "_", with: " ").capitalized
    }
}

public struct SubjectDevelopmentRecord: Codable, Sendable, Equatable, Identifiable {
    public let schemaVersion: String
    public let context: WorkspaceCommandContext
    public let subjectID: String
    public let sourceSubjectID: String
    public let observationID: String
    public let observationType: SubjectObservationType
    public let sourceFamily: SubjectObservationSourceFamily
    public let quality: SubjectObservationQuality
    public let providerQuality: SubjectProviderQuality
    public let eventTime: Date
    public let availableTime: Date
    public let repository: String
    public let eventType: SubjectDevelopmentEventType
    public let cursor: String
    public let rateLimitRemaining: Int
    public let rateLimitResetAt: Date
    public let ref: String
    public let isBot: Bool

    public var id: String { observationID }

    private enum CodingKeys: String, CodingKey, CaseIterable {
        case schemaVersion = "schema_version"
        case context
        case subjectID = "subject_id"
        case sourceSubjectID = "source_subject_id"
        case observationID = "observation_id"
        case observationType = "observation_type"
        case sourceFamily = "source_family"
        case quality
        case providerQuality = "provider_quality"
        case eventTime = "event_time"
        case availableTime = "available_time"
        case repository
        case eventType = "event_type"
        case cursor
        case rateLimitRemaining = "rate_limit_remaining"
        case rateLimitResetAt = "rate_limit_reset_at"
        case ref
        case isBot = "is_bot"
    }

    public init(from decoder: Decoder) throws {
        try decoder.rejectUnknownKeys(allowed: CodingKeys.self)
        let container = try decoder.container(keyedBy: CodingKeys.self)
        schemaVersion = try container.decode(String.self, forKey: .schemaVersion)
        context = try container.decode(WorkspaceCommandContext.self, forKey: .context)
        subjectID = try container.decode(String.self, forKey: .subjectID)
        sourceSubjectID = try container.decode(String.self, forKey: .sourceSubjectID)
        observationID = try container.decode(String.self, forKey: .observationID)
        observationType = try container.decode(SubjectObservationType.self, forKey: .observationType)
        sourceFamily = try container.decode(SubjectObservationSourceFamily.self, forKey: .sourceFamily)
        quality = try container.decode(SubjectObservationQuality.self, forKey: .quality)
        providerQuality = try container.decode(SubjectProviderQuality.self, forKey: .providerQuality)
        eventTime = try decodeSubjectUTCDate(container, forKey: .eventTime)
        availableTime = try decodeSubjectUTCDate(container, forKey: .availableTime)
        repository = try container.decode(String.self, forKey: .repository)
        eventType = try container.decode(SubjectDevelopmentEventType.self, forKey: .eventType)
        cursor = try container.decode(String.self, forKey: .cursor)
        rateLimitRemaining = try container.decode(Int.self, forKey: .rateLimitRemaining)
        rateLimitResetAt = try decodeSubjectUTCDate(container, forKey: .rateLimitResetAt)
        ref = try container.decode(String.self, forKey: .ref)
        isBot = try container.decode(Bool.self, forKey: .isBot)
        guard schemaVersion == "1.0.0",
              subjectMatches(subjectID, #"^subject:[0-9a-f]{32}$"#),
              subjectMatches(sourceSubjectID, #"^[a-z0-9][a-z0-9:_./-]{0,127}$"#),
              subjectMatches(observationID, #"^observation:[0-9a-f]{64}$"#),
              observationType == .githubRelease,
              sourceFamily == .github,
              subjectMatches(repository, #"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$"#),
              subjectSafeText(cursor, maximumLength: 256),
              subjectSafeText(ref, maximumLength: 256),
              (0 ... 100_000).contains(rateLimitRemaining),
              availableTime >= eventTime
        else {
            throw subjectContractError(decoder, "Subject development record violates its contract")
        }
    }
}

private func subjectMatches(_ value: String, _ pattern: String) -> Bool {
    value.range(of: pattern, options: .regularExpression) != nil
}

private func subjectSafeText(_ value: String, maximumLength: Int) -> Bool {
    !value.isEmpty
        && value == value.trimmingCharacters(in: .whitespacesAndNewlines)
        && value.count <= maximumLength
        && value.precomposedStringWithCanonicalMapping == value
        && !value.unicodeScalars.contains { scalar in
            switch scalar.properties.generalCategory {
            case .control, .format, .surrogate, .privateUse, .unassigned: true
            default: false
            }
        }
}

private func subjectEvidenceIDsAreValid(
    _ values: [String],
    prefix: String,
    minimum: Int,
    maximum: Int
) -> Bool {
    let pattern = switch prefix {
    case "chunk": #"^chunk:[0-9a-f]{64}$"#
    case "citation": #"^citation:[0-9a-f]{64}$"#
    default: "(?!)"
    }
    return (minimum ... maximum).contains(values.count)
        && Set(values).count == values.count
        && values.allSatisfy { subjectMatches($0, pattern) }
}

private func subjectNonnegativeDecimal(_ value: String) -> Bool {
    guard subjectMatches(value, #"^[0-9]+(?:\.[0-9]+)?$"#),
          let decimal = Decimal(string: value, locale: Locale(identifier: "en_US_POSIX"))
    else { return false }
    return decimal >= 0
}

private func subjectPositiveDecimal(_ value: String) -> Bool {
    guard subjectNonnegativeDecimal(value),
          let decimal = Decimal(string: value, locale: Locale(identifier: "en_US_POSIX"))
    else { return false }
    return decimal > 0
}

private func subjectContractError(_ decoder: Decoder, _ description: String) -> DecodingError {
    .dataCorrupted(.init(codingPath: decoder.codingPath, debugDescription: description))
}

private func decodeSubjectUTCDate<Key: CodingKey>(
    _ container: KeyedDecodingContainer<Key>,
    forKey key: Key
) throws -> Date {
    let rawValue = try container.decode(String.self, forKey: key)
    guard rawValue.hasSuffix("Z") || rawValue.hasSuffix("+00:00") else {
        throw DecodingError.dataCorruptedError(
            forKey: key,
            in: container,
            debugDescription: "Timestamp must use UTC"
        )
    }
    let fractional = ISO8601DateFormatter()
    fractional.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
    let standard = ISO8601DateFormatter()
    standard.formatOptions = [.withInternetDateTime]
    guard let date = fractional.date(from: rawValue) ?? standard.date(from: rawValue) else {
        throw DecodingError.dataCorruptedError(
            forKey: key,
            in: container,
            debugDescription: "Invalid ISO 8601 timestamp"
        )
    }
    return date
}

private func decodeSubjectUTCDateIfPresent<Key: CodingKey>(
    _ container: KeyedDecodingContainer<Key>,
    forKey key: Key
) throws -> Date? {
    guard container.contains(key), try !container.decodeNil(forKey: key) else { return nil }
    return try decodeSubjectUTCDate(container, forKey: key)
}
