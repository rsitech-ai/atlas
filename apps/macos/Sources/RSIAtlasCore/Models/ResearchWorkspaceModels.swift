import Foundation

public enum ResearchWorkflowStep: String, Codable, Sendable, Equatable, CustomStringConvertible {
    case planned
    case retrieved
    case specialistDone = "specialist_done"
    case drafted
    case numericallyValidated = "numerically_validated"
    case citationsValidated = "citations_validated"
    case lineageValidated = "lineage_validated"
    case awaitingHuman = "awaiting_human"
    case repairReviewRequired = "repair_review_required"
    case completed
    case aborted

    public var description: String { rawValue }
}

public enum ResearchReviewAction: String, Codable, Sendable, Equatable {
    case approve
    case requestMoreEvidence = "request_more_evidence"
    case reject
    case markUnresolved = "mark_unresolved"
}

public struct ResearchChunkSetOption: Codable, Sendable, Equatable, Identifiable {
    public var id: String { chunkSetID }
    public let chunkSetID: String
    public let strategyID: String
    public let chunkCount: Int
    public let indexVersionID: UUID
    public let publicationID: String
    public let activatedAt: String
    public let isCurrent: Bool

    private enum CodingKeys: String, CodingKey {
        case chunkSetID = "chunk_set_id"
        case strategyID = "strategy_id"
        case chunkCount = "chunk_count"
        case indexVersionID = "index_version_id"
        case publicationID = "publication_id"
        case activatedAt = "activated_at"
        case isCurrent = "is_current"
    }
}

public struct ResearchEvidenceOption: Codable, Sendable, Equatable, Identifiable {
    public var id: String { documentVersionID }
    public let documentVersionID: String
    public let title: String
    public let sourceFilename: String?
    public let publishedAt: String
    public let chunkSets: [ResearchChunkSetOption]

    private enum CodingKeys: String, CodingKey {
        case documentVersionID = "document_version_id"
        case title
        case sourceFilename = "source_filename"
        case publishedAt = "published_at"
        case chunkSets = "chunk_sets"
    }
}

public struct ResearchContextProjection: Codable, Sendable, Equatable {
    public let documents: [ResearchEvidenceOption]
}

public struct ResearchQueryDTO: Codable, Sendable, Equatable {
    public let queryID: UUID
    public let text: String
    public let subjectIDs: [String]?
    public let documentVersionIDs: [String]
    public let chunkSetIDs: [String]

    private enum CodingKeys: String, CodingKey {
        case queryID = "query_id"
        case text
        case subjectIDs = "subject_ids"
        case documentVersionIDs = "document_version_ids"
        case chunkSetIDs = "chunk_set_ids"
    }
}

public enum ResearchCoverageStatus: String, Codable, Sendable, Equatable {
    case satisfied
    case partiallySatisfied = "partially_satisfied"
    case conflicted
    case stale
    case missing
    case notApplicable = "not_applicable"
}

public struct ResearchCoverageCell: Codable, Sendable, Equatable, Identifiable {
    public var id: String { requirementID }
    public let requirementID: String
    public let status: ResearchCoverageStatus
    public let detail: String

    private enum CodingKeys: String, CodingKey {
        case requirementID = "requirement_id"
        case status, detail
    }
}

public struct ResearchEvidenceItem: Codable, Sendable, Equatable, Identifiable {
    public var id: String { chunkID }
    public let chunkID: String
    public let textPreview: String
    public let fusionRank: Int
    public let reliabilityScore: Double

    private enum CodingKeys: String, CodingKey {
        case chunkID = "chunk_id"
        case textPreview = "text_preview"
        case fusionRank = "fusion_rank"
        case reliabilityScore = "reliability_score"
    }
}

public struct ResearchEvidencePacket: Codable, Sendable, Equatable {
    public let packetID: String
    public let items: [ResearchEvidenceItem]
    public let coverage: [ResearchCoverageCell]
    public let missingEvidence: [String]
    public let unresolvedConflicts: [String]

    private enum CodingKeys: String, CodingKey {
        case packetID = "packet_id"
        case items, coverage
        case missingEvidence = "missing_evidence"
        case unresolvedConflicts = "unresolved_conflicts"
    }
}

public struct ResearchAbstention: Codable, Sendable, Equatable {
    public let reason: String
    public let coverage: [ResearchCoverageCell]
}

public enum ResearchFindingCompletionStatus: String, Codable, Sendable, Equatable {
    case supported
    case partiallySupported = "partially_supported"
    case conflicted
    case insufficientEvidence = "insufficient_evidence"
    case notApplicable = "not_applicable"
    case failed
}

public struct ResearchFinding: Codable, Sendable, Equatable {
    public let answer: String
    public let supportingChunkIDs: [String]
    public let contradictoryChunkIDs: [String]
    public let assumptions: [String]
    public let uncertainties: [String]
    public let missingEvidence: [String]
    public let completionStatus: ResearchFindingCompletionStatus
    public let confidence: Double

    private enum CodingKeys: String, CodingKey {
        case answer
        case supportingChunkIDs = "supporting_chunk_ids"
        case contradictoryChunkIDs = "contradictory_chunk_ids"
        case assumptions, uncertainties
        case missingEvidence = "missing_evidence"
        case completionStatus = "completion_status"
        case confidence
    }
}

public struct ResearchReportSection: Codable, Sendable, Equatable, Identifiable {
    public var id: String { sectionID }
    public let sectionID: String
    public let title: String
    public let prose: String
    public let assertionIDs: [String]

    private enum CodingKeys: String, CodingKey {
        case sectionID = "section_id"
        case title, prose
        case assertionIDs = "assertion_ids"
    }
}

public struct ResearchReportAssertion: Codable, Sendable, Equatable, Identifiable {
    public var id: String { assertionID }
    public let assertionID: String
    public let statement: String
    public let confidence: Double

    private enum CodingKeys: String, CodingKey {
        case assertionID = "assertion_id"
        case statement, confidence
    }
}

public struct ResearchReportCitation: Codable, Sendable, Equatable, Identifiable {
    public var id: String { citationID }
    public let citationID: String
    public let assertionID: String
    public let chunkID: String
    public let role: String
    public let locator: String

    private enum CodingKeys: String, CodingKey {
        case citationID = "citation_id"
        case assertionID = "assertion_id"
        case chunkID = "chunk_id"
        case role, locator
    }
}

public struct ResearchReportDraft: Codable, Sendable, Equatable, Identifiable {
    public var id: String { reportID }
    public let reportID: String
    public let title: String
    public let version: Int
    public let sections: [ResearchReportSection]
    public let assertions: [ResearchReportAssertion]
    public let citations: [ResearchReportCitation]

    private enum CodingKeys: String, CodingKey {
        case reportID = "report_id"
        case title, version, sections, assertions, citations
    }
}

public enum ResearchRepairNextAction: String, Codable, Sendable, Equatable {
    case startSecondRepair = "start_second_repair"
    case reviewRepairedReport = "review_repaired_report"
    case reviewRepeatedFailure = "review_repeated_failure"
}

public enum ResearchRepairRevalidationOutcome: String, Codable, Sendable, Equatable {
    case passed
    case failed
}

public struct ResearchRepairTask: Codable, Sendable, Equatable, Identifiable {
    public var id: String { taskID }
    public let taskID: String
    public let originalReportID: String
    public let roundNumber: Int
    public let failureKind: String
    public let affectedSectionIDs: [String]
    public let deterministicFailureCodes: [String]
    public let priorRevalidationID: String?

    private enum CodingKeys: String, CodingKey {
        case taskID = "task_id"
        case originalReportID = "original_report_id"
        case roundNumber = "round_number"
        case failureKind = "failure_kind"
        case affectedSectionIDs = "affected_section_ids"
        case deterministicFailureCodes = "deterministic_failure_codes"
        case priorRevalidationID = "prior_revalidation_id"
    }
}

public enum ResearchRepairRetrievalStrategy: String, Codable, Sendable, Equatable {
    case exactCitationSearch = "exact_citation_search"
    case contradictionProbe = "contradiction_probe"
    case freshnessRefresh = "freshness_refresh"
    case entityResolutionProbe = "entity_resolution_probe"
}

public enum ResearchRetrievalOutcome: String, Codable, Sendable, Equatable {
    case packet
    case abstain
}

public struct ResearchRepairRetrievalExpansion: Codable, Sendable, Equatable, Identifiable {
    public var id: String { expansionID }
    public let expansionID: String
    public let taskID: String
    public let expandedRunID: String
    public let strategy: ResearchRepairRetrievalStrategy
    public let outcome: ResearchRetrievalOutcome
    public let packetID: String?
    public let createdAt: String

    private enum CodingKeys: String, CodingKey {
        case expansionID = "expansion_id"
        case taskID = "task_id"
        case expandedRunID = "expanded_run_id"
        case strategy, outcome
        case packetID = "packet_id"
        case createdAt = "created_at"
    }
}

public struct ResearchRepairSectionEdit: Codable, Sendable, Equatable {
    public let schemaVersion = "1.0.0"
    public let sectionID: String
    public let title: String
    public let prose: String

    public init(sectionID: String, title: String, prose: String) {
        self.sectionID = sectionID
        self.title = title
        self.prose = prose
    }

    private enum CodingKeys: String, CodingKey {
        case schemaVersion = "schema_version"
        case sectionID = "section_id"
        case title, prose
    }
}

public struct ResearchRepairAssessment: Codable, Sendable, Equatable, Identifiable {
    public var id: String { assessmentID }
    public let assessmentID: String
    public let candidateReportID: String
    public let nextRoundAllowed: Bool
    public let evaluatedAt: String

    private enum CodingKeys: String, CodingKey {
        case assessmentID = "assessment_id"
        case candidateReportID = "candidate_report_id"
        case nextRoundAllowed = "next_round_allowed"
        case evaluatedAt = "evaluated_at"
    }
}

public struct ResearchRepairRevalidation: Codable, Sendable, Equatable, Identifiable {
    public var id: String { revalidationID }
    public let revalidationID: String
    public let outcome: ResearchRepairRevalidationOutcome
    public let nextAction: ResearchRepairNextAction
    public let deterministicFailureCodes: [String]
    public let evaluatedAt: String

    private enum CodingKeys: String, CodingKey {
        case revalidationID = "revalidation_id"
        case outcome
        case nextAction = "next_action"
        case deterministicFailureCodes = "deterministic_failure_codes"
        case evaluatedAt = "evaluated_at"
    }
}

public struct ResearchRepairCycle: Codable, Sendable, Equatable, Identifiable {
    public var id: String { task.taskID }
    public let task: ResearchRepairTask
    public let assessment: ResearchRepairAssessment?
    public let revalidation: ResearchRepairRevalidation?
    public let retrievalExpansions: [ResearchRepairRetrievalExpansion]

    private enum CodingKeys: String, CodingKey {
        case task, assessment, revalidation
        case retrievalExpansions = "retrieval_expansions"
    }

    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        task = try container.decode(ResearchRepairTask.self, forKey: .task)
        assessment = try container.decodeIfPresent(
            ResearchRepairAssessment.self, forKey: .assessment)
        revalidation = try container.decodeIfPresent(
            ResearchRepairRevalidation.self,
            forKey: .revalidation
        )
        retrievalExpansions =
            try container.decodeIfPresent(
                [ResearchRepairRetrievalExpansion].self,
                forKey: .retrievalExpansions
            ) ?? []
    }

    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(task, forKey: .task)
        try container.encodeIfPresent(assessment, forKey: .assessment)
        try container.encodeIfPresent(revalidation, forKey: .revalidation)
        try container.encode(retrievalExpansions, forKey: .retrievalExpansions)
    }
}

public struct ResearchRepairSubmission: Codable, Sendable, Equatable {
    public let task: ResearchRepairTask
    public let assessment: ResearchRepairAssessment
    public let revalidation: ResearchRepairRevalidation
}

public struct ResearchRepairExpansionResponse: Codable, Sendable, Equatable {
    public let expansion: ResearchRepairRetrievalExpansion
}

public enum ResearchDataPlane: String, Codable, Sendable, Equatable {
    case denseDocument = "dense_document"
    case lexical
    case exactIdentifier = "exact_identifier"
    case structuredRelational = "structured_relational"
    case timeSeries = "time_series"
    case evidenceEdge = "evidence_edge"
    case chainSnapshot = "chain_snapshot"
    case development
    case calculation
}

public struct ResearchComponentRank: Codable, Sendable, Equatable {
    public let dataPlane: ResearchDataPlane
    public let rank: Int
    public let rawScore: Double

    private enum CodingKeys: String, CodingKey {
        case dataPlane = "data_plane"
        case rank
        case rawScore = "raw_score"
    }
}

public struct ResolvedResearchCitation: Codable, Sendable, Equatable, Identifiable {
    public var id: String { citationID }
    public let citationID: String
    public let assertionID: String
    public let chunkID: String
    public let documentVersionID: String
    public let chunkSetID: String
    public let publicationID: String
    public let locator: String
    public let excerptHash: String
    public let textPreview: String
    public let pageNumbers: [Int]
    public let componentRanks: [ResearchComponentRank]

    private enum CodingKeys: String, CodingKey {
        case citationID = "citation_id"
        case assertionID = "assertion_id"
        case chunkID = "chunk_id"
        case documentVersionID = "document_version_id"
        case chunkSetID = "chunk_set_id"
        case publicationID = "publication_id"
        case locator
        case excerptHash = "excerpt_hash"
        case textPreview = "text_preview"
        case pageNumbers = "page_numbers"
        case componentRanks = "component_ranks"
    }
}

public enum ResearchWorkflowIssueCode: String, Codable, Sendable, Equatable {
    case citationPacketItemMissing = "citation_packet_item_missing"
    case citationExcerptHashMismatch = "citation_excerpt_hash_mismatch"
    case citationChunkMissing = "citation_chunk_missing"
}

public struct ResearchWorkflowIssue: Codable, Sendable, Equatable, Identifiable {
    public var id: String { "\(code.rawValue):\(citationID ?? "workflow")" }
    public let code: ResearchWorkflowIssueCode
    public let detail: String
    public let citationID: String?

    private enum CodingKeys: String, CodingKey {
        case code, detail
        case citationID = "citation_id"
    }
}

public struct ResearchReviewDecision: Codable, Sendable, Equatable {
    public let decisionID: UUID
    public let reportID: String
    public let action: ResearchReviewAction
    public let rationale: String

    private enum CodingKeys: String, CodingKey {
        case decisionID = "decision_id"
        case reportID = "report_id"
        case action, rationale
    }
}

public struct ResearchWorkflowDetail: Codable, Sendable, Equatable {
    public let checkpoint: ResearchWorkflowCheckpoint
    public let title: String
    public let query: ResearchQueryDTO?
    public let packet: ResearchEvidencePacket?
    public let abstention: ResearchAbstention?
    public let finding: ResearchFinding?
    public let report: ResearchReportDraft?
    public let reportVersions: [ResearchReportDraft]
    public let repairCycles: [ResearchRepairCycle]
    public let citations: [ResolvedResearchCitation]
    public let issues: [ResearchWorkflowIssue]
    public let review: ResearchReviewDecision?

    private enum CodingKeys: String, CodingKey {
        case checkpoint, title, query, packet, abstention, finding, report
        case reportVersions = "report_versions"
        case repairCycles = "repair_cycles"
        case citations, issues, review
    }
}

public struct ResearchWorkflowDetailResponse: Codable, Sendable, Equatable {
    public let workflow: ResearchWorkflowDetail
}
