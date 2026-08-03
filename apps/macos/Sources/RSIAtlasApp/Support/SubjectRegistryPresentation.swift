import RSIAtlasCore

enum SubjectRegistryAccessibility {
    static let loading = "subjects.loading"
    static let empty = "subjects.empty"
    static let failure = "subjects.failure"
    static let stale = "subjects.stale"
    static let retry = "subjects.retry"
    static let list = "subjects.list"
    static let detail = "subjects.detail"
    static let relationships = "subjects.relationships"
}

struct SubjectDossierCategoryPresentation: Equatable {
    let title: String
    let value: String
    let detail: String
    let systemImage: String
    let accessibilityIdentifier: String

    static let cards: [Self] = [
        card("Tokenomics", "chart.pie", "tokenomics"),
        card("Security", "lock.shield", "security"),
        card("Governance", "person.3.sequence", "governance"),
        card("Treasury", "building.columns", "treasury"),
        card("Development", "hammer", "development"),
    ]

    private static func card(_ title: String, _ systemImage: String, _ identifier: String) -> Self {
        Self(
            title: title,
            value: "Unavailable",
            detail: "Subject-linked authority is not connected in this build.",
            systemImage: systemImage,
            accessibilityIdentifier: "subjects.category.\(identifier)"
        )
    }
}

enum SubjectDynamicAuthorityPresentation: String, CaseIterable, Equatable {
    case alerts
    case research
    case market
    case chain
    case claims
    case contradictions

    static func ordered(
        alerts: SubjectAlertEvidence,
        research: SubjectResearchEvidence,
        market: SubjectMarketEvidence,
        chain: SubjectChainEvidence,
        claims: SubjectClaimEvidence,
        contradictions: SubjectContradictionEvidence
    ) -> [Self] {
        let entries: [(Self, Bool)] = [
            (.alerts, alerts.hasAvailableRecords),
            (.research, research.hasAvailableRecords),
            (.market, market.hasAvailableRecords),
            (.chain, chain.hasAvailableRecords),
            (.claims, claims.hasAvailableRecords),
            (.contradictions, contradictions.hasAvailableRecords),
        ]
        return entries.filter(\.1).map(\.0) + entries.filter { !$0.1 }.map(\.0)
    }
}

private extension SubjectAlertEvidence {
    var hasAvailableRecords: Bool {
        guard case let .available(records) = self else { return false }
        return !records.isEmpty
    }
}

private extension SubjectResearchEvidence {
    var hasAvailableRecords: Bool {
        guard case let .available(records) = self else { return false }
        return !records.isEmpty
    }
}

private extension SubjectMarketEvidence {
    var hasAvailableRecords: Bool {
        guard case let .available(records) = self else { return false }
        return !records.isEmpty
    }
}

private extension SubjectChainEvidence {
    var hasAvailableRecords: Bool {
        guard case let .available(records) = self else { return false }
        return !records.isEmpty
    }
}

private extension SubjectClaimEvidence {
    var hasAvailableRecords: Bool {
        guard case let .available(records) = self else { return false }
        return !records.isEmpty
    }
}

private extension SubjectContradictionEvidence {
    var hasAvailableRecords: Bool {
        guard case let .available(records) = self else { return false }
        return !records.isEmpty
    }
}

enum SubjectRelationshipPresentation {
    static func value(for evidence: SubjectRelationshipEvidence) -> String {
        switch evidence {
        case .empty:
            "No relationships"
        case let .available(relationships):
            "\(relationships.count) evidenced"
        case .unavailable:
            "Unavailable"
        }
    }

    static func directionLabel(
        type: SubjectRelationshipType,
        selectedIsSource: Bool
    ) -> String {
        if selectedIsSource {
            switch type {
            case .operatesOn: "Operates on"
            case .issues: "Issues"
            case .governedBy: "Governed by"
            case .developedIn: "Developed in"
            case .deployedAs: "Deployed as"
            case .controlledBy: "Controlled by"
            case .auditedIn: "Audited in"
            case .competesWith: "Competes with"
            }
        } else {
            switch type {
            case .operatesOn: "Operated on by"
            case .issues: "Issued by"
            case .governedBy: "Governs"
            case .developedIn: "Development home for"
            case .deployedAs: "Deployment target for"
            case .controlledBy: "Controls"
            case .auditedIn: "Audit evidence for"
            case .competesWith: "Competes with"
            }
        }
    }
}

enum SubjectDocumentPresentation {
    static func value(for evidence: SubjectDocumentEvidence) -> String {
        switch evidence {
        case .empty:
            "No linked documents"
        case let .available(documents):
            documents.count == 1 ? "1 active document" : "\(documents.count) active documents"
        case .unavailable:
            "Unavailable"
        }
    }

    static func detail(for evidence: SubjectDocumentEvidence) -> String {
        switch evidence {
        case .empty:
            "No active publication is bound to this canonical subject."
        case .available:
            "Exact active publications confirmed for this subject."
        case .unavailable:
            "Subject-linked document authority could not be loaded."
        }
    }
}

enum SubjectResearchPresentation {
    static func value(for evidence: SubjectResearchEvidence) -> String {
        switch evidence {
        case .empty:
            "No linked research"
        case let .available(records):
            records.count == 1 ? "1 workflow" : "\(records.count) workflows"
        case .unavailable:
            "Unavailable"
        }
    }

    static func detail(for evidence: SubjectResearchEvidence) -> String {
        switch evidence {
        case .empty:
            "No durable workflow query names this canonical subject."
        case .available:
            "Durable workflows with an exact canonical subject scope."
        case .unavailable:
            "Subject-linked research authority could not be loaded."
        }
    }

    static func step(_ value: ResearchWorkflowStep) -> String {
        value.rawValue.replacingOccurrences(of: "_", with: " ").capitalized
    }
}

enum SubjectAlertPresentation {
    static func value(for evidence: SubjectAlertEvidence) -> String {
        switch evidence {
        case .empty:
            "No linked alerts"
        case let .available(records):
            records.count == 1 ? "1 alert" : "\(records.count) alerts"
        case .unavailable:
            "Unavailable"
        }
    }

    static func detail(for evidence: SubjectAlertEvidence) -> String {
        switch evidence {
        case .empty:
            "No durable alert names this canonical subject."
        case .available:
            "Durable monitoring alerts with an exact canonical subject scope."
        case .unavailable:
            "Subject-linked alert authority could not be loaded."
        }
    }
}

enum SubjectMarketPresentation {
    static func value(for evidence: SubjectMarketEvidence) -> String {
        switch evidence {
        case .empty:
            "No linked market observations"
        case let .available(records):
            records.count == 1 ? "1 market observation" : "\(records.count) market observations"
        case .unavailable:
            "Unavailable"
        }
    }

    static func detail(for evidence: SubjectMarketEvidence) -> String {
        switch evidence {
        case .empty:
            "No durable market observation is bound to this canonical subject."
        case .available:
            "Exact decimal market observations with preserved source identity."
        case .unavailable:
            "Subject-linked market authority could not be loaded."
        }
    }
}

enum SubjectChainPresentation {
    static func value(for evidence: SubjectChainEvidence) -> String {
        switch evidence {
        case .empty:
            "No linked chain observations"
        case let .available(records):
            records.count == 1 ? "1 chain observation" : "\(records.count) chain observations"
        case .unavailable:
            "Unavailable"
        }
    }

    static func detail(for evidence: SubjectChainEvidence) -> String {
        switch evidence {
        case .empty:
            "No durable chain observation is bound to this canonical subject."
        case .available:
            "Exact chain pins with current quality and finality."
        case .unavailable:
            "Subject-linked chain authority could not be loaded."
        }
    }
}

enum SubjectClaimPresentation {
    static func value(for evidence: SubjectClaimEvidence) -> String {
        switch evidence {
        case .empty:
            "No linked claims"
        case let .available(records):
            records.count == 1 ? "1 report assertion" : "\(records.count) report assertions"
        case .unavailable:
            "Unavailable"
        }
    }

    static func detail(for evidence: SubjectClaimEvidence) -> String {
        switch evidence {
        case .empty:
            "No durable report assertion is bound to this canonical subject."
        case .available:
            "Atomic report assertions with exact evidence and workflow/review state."
        case .unavailable:
            "Subject-linked claim authority could not be loaded."
        }
    }

    static func state(for record: SubjectClaimRecord) -> String {
        if let reviewAction = record.reviewAction {
            return "Review: \(reviewAction.displayName)"
        }
        return "Workflow: \(SubjectResearchPresentation.step(record.workflowStep))"
    }
}

enum SubjectContradictionPresentation {
    static func value(for evidence: SubjectContradictionEvidence) -> String {
        switch evidence {
        case .empty:
            "No explicit contradictions"
        case let .available(records):
            records.count == 1 ? "1 conflicted assertion" : "\(records.count) conflicted assertions"
        case .unavailable:
            "Unavailable"
        }
    }

    static func detail(for evidence: SubjectContradictionEvidence) -> String {
        switch evidence {
        case .empty:
            "No assertion carries explicit contradictory evidence."
        case .available:
            "Assertions carrying explicit contradictory evidence; classification is not inferred."
        case .unavailable:
            "Subject-linked contradiction authority could not be loaded."
        }
    }

    static func state(for record: SubjectContradictionRecord) -> String {
        if let reviewAction = record.reviewAction {
            return "Review: \(reviewAction.displayName)"
        }
        return "Workflow: \(SubjectResearchPresentation.step(record.workflowStep))"
    }
}
