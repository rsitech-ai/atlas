import Foundation

public enum OverviewDataState: String, Codable, Sendable, Equatable {
    case available
    case empty
    case developmentOnly = "development_only"
    case unavailable
}

public struct WorkspaceCommandContext: Codable, Sendable, Equatable {
    public let tenantID: UUID
    public let workspaceID: UUID
    public let actorID: UUID
    public let traceID: UUID

    public init(tenantID: UUID, workspaceID: UUID, actorID: UUID, traceID: UUID) {
        self.tenantID = tenantID
        self.workspaceID = workspaceID
        self.actorID = actorID
        self.traceID = traceID
    }

    private enum CodingKeys: String, CodingKey, CaseIterable {
        case tenantID = "tenant_id"
        case workspaceID = "workspace_id"
        case actorID = "actor_id"
        case traceID = "trace_id"
    }

    public init(from decoder: Decoder) throws {
        try decoder.rejectUnknownKeys(allowed: CodingKeys.self)
        let container = try decoder.container(keyedBy: CodingKeys.self)
        tenantID = try container.decode(UUID.self, forKey: .tenantID)
        workspaceID = try container.decode(UUID.self, forKey: .workspaceID)
        actorID = try container.decode(UUID.self, forKey: .actorID)
        traceID = try container.decode(UUID.self, forKey: .traceID)
    }
}

public struct WorkflowOverview: Codable, Sendable, Equatable {
    public let state: OverviewDataState
    public let visibleCount: Int
    public let hasMore: Bool
    public let inProgress: Int
    public let awaitingReview: Int
    public let completed: Int
    public let failed: Int
    public let latestUpdatedAt: Date?

    private enum CodingKeys: String, CodingKey, CaseIterable {
        case state
        case visibleCount = "visible_count"
        case hasMore = "has_more"
        case inProgress = "in_progress"
        case awaitingReview = "awaiting_review"
        case completed
        case failed
        case latestUpdatedAt = "latest_updated_at"
    }

    public init(from decoder: Decoder) throws {
        try decoder.rejectUnknownKeys(allowed: CodingKeys.self)
        let container = try decoder.container(keyedBy: CodingKeys.self)
        state = try container.decode(OverviewDataState.self, forKey: .state)
        visibleCount = try container.decode(Int.self, forKey: .visibleCount)
        hasMore = try container.decode(Bool.self, forKey: .hasMore)
        inProgress = try container.decode(Int.self, forKey: .inProgress)
        awaitingReview = try container.decode(Int.self, forKey: .awaitingReview)
        completed = try container.decode(Int.self, forKey: .completed)
        failed = try container.decode(Int.self, forKey: .failed)
        latestUpdatedAt = try decodeUTCDateIfPresent(container, forKey: .latestUpdatedAt)
        try validateBoundedCounts(
            state: state,
            visibleCount: visibleCount,
            hasMore: hasMore,
            categories: [inProgress, awaitingReview, completed, failed],
            latest: latestUpdatedAt,
            decoder: decoder
        )
    }
}

public struct SourceOverview: Codable, Sendable, Equatable {
    public let state: OverviewDataState
    public let visibleCount: Int
    public let hasMore: Bool
    public let healthy: Int
    public let degraded: Int
    public let stale: Int
    public let unavailable: Int
    public let latestCollectedAt: Date?

    private enum CodingKeys: String, CodingKey, CaseIterable {
        case state
        case visibleCount = "visible_count"
        case hasMore = "has_more"
        case healthy
        case degraded
        case stale
        case unavailable
        case latestCollectedAt = "latest_collected_at"
    }

    public init(from decoder: Decoder) throws {
        try decoder.rejectUnknownKeys(allowed: CodingKeys.self)
        let container = try decoder.container(keyedBy: CodingKeys.self)
        state = try container.decode(OverviewDataState.self, forKey: .state)
        visibleCount = try container.decode(Int.self, forKey: .visibleCount)
        hasMore = try container.decode(Bool.self, forKey: .hasMore)
        healthy = try container.decode(Int.self, forKey: .healthy)
        degraded = try container.decode(Int.self, forKey: .degraded)
        stale = try container.decode(Int.self, forKey: .stale)
        unavailable = try container.decode(Int.self, forKey: .unavailable)
        latestCollectedAt = try decodeUTCDateIfPresent(container, forKey: .latestCollectedAt)
        try validateBoundedCounts(
            state: state,
            visibleCount: visibleCount,
            hasMore: hasMore,
            categories: [healthy, degraded, stale, unavailable],
            latest: latestCollectedAt,
            decoder: decoder
        )
    }
}

public struct AlertOverview: Codable, Sendable, Equatable {
    public let state: OverviewDataState
    public let visibleCount: Int
    public let hasMore: Bool
    public let open: Int
    public let resolved: Int
    public let criticalOpen: Int
    public let awaitingReview: Int
    public let latestDetectedAt: Date?

    private enum CodingKeys: String, CodingKey, CaseIterable {
        case state
        case visibleCount = "visible_count"
        case hasMore = "has_more"
        case open
        case resolved
        case criticalOpen = "critical_open"
        case awaitingReview = "awaiting_review"
        case latestDetectedAt = "latest_detected_at"
    }

    public init(from decoder: Decoder) throws {
        try decoder.rejectUnknownKeys(allowed: CodingKeys.self)
        let container = try decoder.container(keyedBy: CodingKeys.self)
        state = try container.decode(OverviewDataState.self, forKey: .state)
        visibleCount = try container.decode(Int.self, forKey: .visibleCount)
        hasMore = try container.decode(Bool.self, forKey: .hasMore)
        open = try container.decode(Int.self, forKey: .open)
        resolved = try container.decode(Int.self, forKey: .resolved)
        criticalOpen = try container.decode(Int.self, forKey: .criticalOpen)
        awaitingReview = try container.decode(Int.self, forKey: .awaitingReview)
        latestDetectedAt = try decodeUTCDateIfPresent(container, forKey: .latestDetectedAt)
        try validateBoundedCounts(
            state: state,
            visibleCount: visibleCount,
            hasMore: hasMore,
            categories: [open, resolved],
            latest: latestDetectedAt,
            decoder: decoder
        )
        guard criticalOpen >= 0, awaitingReview >= 0,
              criticalOpen <= open, awaitingReview <= open
        else {
            throw overviewContractError(decoder, "Alert subsets exceed open alerts")
        }
    }
}

public struct RegressionOverview: Codable, Sendable, Equatable {
    public let state: OverviewDataState
    public let passingChecks: Int?
    public let failingChecks: Int?
    public let latestCompletedAt: Date?
    public let summary: String

    private enum CodingKeys: String, CodingKey, CaseIterable {
        case state
        case passingChecks = "passing_checks"
        case failingChecks = "failing_checks"
        case latestCompletedAt = "latest_completed_at"
        case summary
    }

    public init(from decoder: Decoder) throws {
        try decoder.rejectUnknownKeys(allowed: CodingKeys.self)
        let container = try decoder.container(keyedBy: CodingKeys.self)
        state = try container.decode(OverviewDataState.self, forKey: .state)
        passingChecks = try container.decodeIfPresent(Int.self, forKey: .passingChecks)
        failingChecks = try container.decodeIfPresent(Int.self, forKey: .failingChecks)
        latestCompletedAt = try decodeUTCDateIfPresent(container, forKey: .latestCompletedAt)
        summary = try container.decode(String.self, forKey: .summary)
        guard isSafeOverviewText(summary, maximumLength: 240) else {
            throw overviewContractError(decoder, "Regression summary is invalid")
        }
        switch state {
        case .unavailable:
            guard passingChecks == nil, failingChecks == nil, latestCompletedAt == nil else {
                throw overviewContractError(decoder, "Unavailable regression carries run evidence")
            }
        case .available, .developmentOnly:
            guard let passingChecks, let failingChecks, latestCompletedAt != nil,
                  passingChecks >= 0, failingChecks >= 0
            else {
                throw overviewContractError(decoder, "Regression run evidence is incomplete")
            }
        case .empty:
            throw overviewContractError(decoder, "Regression state is invalid")
        }
    }
}

public struct CommandCenterOverview: Codable, Sendable, Equatable {
    public let schemaVersion: String
    public let context: WorkspaceCommandContext
    public let generatedAt: Date
    public let workflows: WorkflowOverview
    public let sources: SourceOverview
    public let alerts: AlertOverview
    public let regressions: RegressionOverview

    private enum CodingKeys: String, CodingKey, CaseIterable {
        case schemaVersion = "schema_version"
        case context
        case generatedAt = "generated_at"
        case workflows
        case sources
        case alerts
        case regressions
    }

    public init(from decoder: Decoder) throws {
        try decoder.rejectUnknownKeys(allowed: CodingKeys.self)
        let container = try decoder.container(keyedBy: CodingKeys.self)
        schemaVersion = try container.decode(String.self, forKey: .schemaVersion)
        context = try container.decode(WorkspaceCommandContext.self, forKey: .context)
        generatedAt = try decodeUTCDate(container, forKey: .generatedAt)
        workflows = try container.decode(WorkflowOverview.self, forKey: .workflows)
        sources = try container.decode(SourceOverview.self, forKey: .sources)
        alerts = try container.decode(AlertOverview.self, forKey: .alerts)
        regressions = try container.decode(RegressionOverview.self, forKey: .regressions)
        guard schemaVersion == "1.0.0" else {
            throw overviewContractError(decoder, "Unsupported Command Center schema")
        }
    }

    public static var decoder: JSONDecoder { SystemStatus.decoder }
}

private func validateBoundedCounts(
    state: OverviewDataState,
    visibleCount: Int,
    hasMore: Bool,
    categories: [Int],
    latest: Date?,
    decoder: Decoder
) throws {
    guard state == .available || state == .empty,
          (0 ... 200).contains(visibleCount),
          categories.allSatisfy({ $0 >= 0 }),
          categories.reduce(0, +) == visibleCount,
          !hasMore || visibleCount == 200
    else {
        throw overviewContractError(decoder, "Overview count state is inconsistent")
    }
    if state == .empty {
        guard visibleCount == 0, !hasMore, latest == nil else {
            throw overviewContractError(decoder, "Empty overview carries evidence")
        }
    } else {
        guard visibleCount > 0, latest != nil else {
            throw overviewContractError(decoder, "Available overview lacks evidence")
        }
    }
}

private func isSafeOverviewText(_ value: String, maximumLength: Int) -> Bool {
    !value.isEmpty
        && value == value.trimmingCharacters(in: .whitespacesAndNewlines)
        && value.count <= maximumLength
        && !value.unicodeScalars.contains { scalar in
            switch scalar.properties.generalCategory {
            case .control, .format, .surrogate, .privateUse, .unassigned:
                true
            default:
                false
            }
        }
}

private func overviewContractError(_ decoder: Decoder, _ description: String) -> DecodingError {
    .dataCorrupted(
        .init(codingPath: decoder.codingPath, debugDescription: description)
    )
}

private func decodeUTCDate<Key: CodingKey>(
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

private func decodeUTCDateIfPresent<Key: CodingKey>(
    _ container: KeyedDecodingContainer<Key>,
    forKey key: Key
) throws -> Date? {
    guard container.contains(key), try !container.decodeNil(forKey: key) else { return nil }
    return try decodeUTCDate(container, forKey: key)
}
