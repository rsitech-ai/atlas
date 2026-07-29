import Foundation
import Observation

public enum DocumentProcessingFailure: Sendable, Equatable {
    case unavailable
    case httpStatus(Int)
    case incompatibleContract
    case pageOutOfBounds

    public var title: String {
        switch self {
        case .unavailable:
            "Local engine unavailable"
        case .httpStatus, .incompatibleContract:
            "Processing response rejected"
        case .pageOutOfBounds:
            "Page unavailable"
        }
    }

    public var message: String {
        switch self {
        case .unavailable:
            "The local engine could not be reached. No remote fallback was used."
        case let .httpStatus(code):
            "The local engine returned HTTP \(code)."
        case .incompatibleContract:
            "The local engine returned incompatible processing evidence."
        case .pageOutOfBounds:
            "The requested canonical page is out of bounds."
        }
    }
}

public enum DocumentProcessingViewState: Sendable, Equatable {
    case idle
    case running
    case loaded(status: DocumentProcessingStatus, page: CanonicalPageEvidence?)
    case failed(DocumentProcessingFailure)
}

public enum ResearchEvidencePreparationState: Sendable, Equatable {
    case idle
    case chunking
    case indexing(strategy: String)
    case publishing
    case published(index: RetrievalIndexSummaryDTO)
    case failed(DocumentProcessingFailure)
}

@MainActor
@Observable
public final class DocumentProcessingStore {
    public private(set) var state: DocumentProcessingViewState = .idle
    public private(set) var preparationState: ResearchEvidencePreparationState = .idle
    public private(set) var selectedPage = 1
    public private(set) var showNormalizedText = false
    private let client: any DocumentProcessing
    private var generation = 0
    private var preparationGeneration = 0

    public init(client: any DocumentProcessing) {
        self.client = client
    }

    public func process(acquisitionID: UUID) async {
        generation += 1
        preparationGeneration += 1
        let token = generation
        state = .running
        preparationState = .idle
        do {
            let status = try await client.startProcessing(acquisitionID: acquisitionID)
            guard token == generation else { return }
            var page: CanonicalPageEvidence?
            if let version = status.documentVersionID, status.state == .canonicalized {
                page = try await client.canonicalPage(documentVersionID: version, pageNumber: 1)
                selectedPage = 1
            }
            guard token == generation else { return }
            state = .loaded(status: status, page: page)
        } catch {
            guard token == generation else { return }
            state = .failed(Self.failure(for: error))
        }
    }

    public func prepareForResearch() async {
        guard case let .loaded(status, _) = state,
              status.state == .canonicalized,
              let documentVersionID = status.documentVersionID
        else { return }
        preparationGeneration += 1
        let token = preparationGeneration
        preparationState = .chunking
        do {
            let chunkSets = try await client.startChunking(
                documentVersionID: documentVersionID
            )
            guard token == preparationGeneration else { return }
            guard let selected = chunkSets.first(where: { $0.strategyID == "parent_child" })
                ?? chunkSets.first
            else {
                throw DocumentProcessingClientError.incompatibleContract
            }
            preparationState = .indexing(strategy: selected.strategyID)
            let staged = try await client.startIndexing(chunkSetID: selected.chunkSetID)
            guard token == preparationGeneration else { return }
            preparationState = .publishing
            let published = try await client.activatePublication(
                indexVersionID: staged.indexVersionID
            )
            guard token == preparationGeneration else { return }
            guard published.searchable, published.status == "active" else {
                throw DocumentProcessingClientError.incompatibleContract
            }
            preparationState = .published(index: published)
        } catch {
            guard token == preparationGeneration else { return }
            preparationState = .failed(Self.failure(for: error))
        }
    }

    public func selectPage(_ pageNumber: Int) async {
        guard case let .loaded(status, _) = state, let version = status.documentVersionID else {
            return
        }
        generation += 1
        let token = generation
        do {
            let page = try await client.canonicalPage(documentVersionID: version, pageNumber: pageNumber)
            guard token == generation else { return }
            selectedPage = pageNumber
            state = .loaded(status: status, page: page)
        } catch {
            guard token == generation else { return }
            state = .failed(Self.failure(for: error))
        }
    }

    public func toggleNormalizedText() {
        showNormalizedText.toggle()
    }

    private static func failure(for error: any Error) -> DocumentProcessingFailure {
        guard let clientError = error as? DocumentProcessingClientError else {
            return .unavailable
        }
        switch clientError {
        case .transportUnavailable, .invalidResponse, .authenticationFailed, .authenticationRequired:
            return .unavailable
        case let .httpStatus(code):
            return .httpStatus(code)
        case .incompatibleContract:
            return .incompatibleContract
        case .pageOutOfBounds:
            return .pageOutOfBounds
        }
    }
}
