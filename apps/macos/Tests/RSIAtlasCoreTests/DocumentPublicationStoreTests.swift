import Foundation
import Testing

@testable import RSIAtlasCore

@MainActor
struct DocumentPublicationStoreTests {
    @Test
    func preparesCanonicalEvidenceThroughChunkIndexAndPublication() async {
        let client = RecordingDocumentPublicationClient()
        let store = DocumentProcessingStore(client: client)

        await store.process(acquisitionID: acquisitionID)
        await store.prepareForResearch()

        #expect(client.chunkedDocumentIDs == [documentVersionID])
        #expect(client.indexedChunkSetIDs == [parentChildChunkSetID])
        #expect(client.activatedIndexIDs == [indexVersionID])
        #expect(store.preparationState == .published(index: client.publishedIndex))
    }

    @Test
    func pageInspectionDoesNotCancelEvidencePreparation() async {
        let client = BlockingDocumentPublicationClient()
        let store = DocumentProcessingStore(client: client)
        await store.process(acquisitionID: acquisitionID)

        let preparation = Task { await store.prepareForResearch() }
        await client.waitForChunkingStart()
        await store.selectPage(1)
        await client.releaseChunking()
        await preparation.value

        #expect(store.preparationState == .published(index: client.publishedIndex))
    }
}

private final class RecordingDocumentPublicationClient: DocumentProcessing, @unchecked Sendable {
    private(set) var chunkedDocumentIDs: [String] = []
    private(set) var indexedChunkSetIDs: [String] = []
    private(set) var activatedIndexIDs: [UUID] = []

    let publishedIndex = RetrievalIndexSummaryDTO(
        schemaVersion: "rsi-atlas.retrieval-index-summary.v1",
        indexVersionID: indexVersionID,
        documentVersionID: documentVersionID,
        chunkSetID: parentChildChunkSetID,
        status: "active",
        denseCardinality: 2,
        lexicalCardinality: 2,
        exactIdentifierCardinality: 0,
        searchable: true,
        developmentFixtureEmbeddings: true
    )

    func startProcessing(acquisitionID: UUID) async throws -> DocumentProcessingStatus {
        try JSONDecoder().decode(
            DocumentProcessingStatus.self,
            from: Data(
                """
                {
                  "schema_version": "rsi-atlas.document-processing.status.v1",
                  "acquisition_id": "\(acquisitionID.uuidString.lowercased())",
                  "state": "canonicalized",
                  "parse_attempt_id": null,
                  "document_version_id": "\(documentVersionID)",
                  "canonical_content_hash": "\(String(repeating: "a", count: 64))",
                  "page_count": 1,
                  "warnings": [],
                  "failure_code": null
                }
                """.utf8
            )
        )
    }

    func processingStatus(acquisitionID: UUID) async throws -> DocumentProcessingStatus {
        try await startProcessing(acquisitionID: acquisitionID)
    }

    func canonicalPage(
        documentVersionID: String,
        pageNumber: Int
    ) async throws -> CanonicalPageEvidence {
        try JSONDecoder().decode(
            CanonicalPageEvidence.self,
            from: Data(
                """
                {
                  "schema_version": "rsi-atlas.canonical-page.v1",
                  "document_version_id": "\(documentVersionID)",
                  "page_number": \(pageNumber),
                  "raw_text": "Protocol evidence",
                  "normalized_text": "Protocol evidence",
                  "element_count": 0,
                  "elements": [],
                  "source_artifact_digest": "\(String(repeating: "b", count: 64))",
                  "canonical_content_hash": "\(String(repeating: "a", count: 64))",
                  "parser_name": "pypdf",
                  "parser_version": "6.14.2"
                }
                """.utf8
            )
        )
    }

    func startChunking(documentVersionID: String) async throws -> [ChunkSetSummaryDTO] {
        chunkedDocumentIDs.append(documentVersionID)
        return [
            ChunkSetSummaryDTO(
                documentVersionID: documentVersionID,
                chunkSetID: "chunkset:alternate",
                strategyID: "fixed_window",
                chunkCount: 2
            ),
            ChunkSetSummaryDTO(
                documentVersionID: documentVersionID,
                chunkSetID: parentChildChunkSetID,
                strategyID: "parent_child",
                chunkCount: 2
            ),
        ]
    }

    func startIndexing(chunkSetID: String) async throws -> RetrievalIndexSummaryDTO {
        indexedChunkSetIDs.append(chunkSetID)
        return RetrievalIndexSummaryDTO(
            schemaVersion: "rsi-atlas.retrieval-index-summary.v1",
            indexVersionID: indexVersionID,
            documentVersionID: documentVersionID,
            chunkSetID: chunkSetID,
            status: "staging",
            denseCardinality: 2,
            lexicalCardinality: 2,
            exactIdentifierCardinality: 0,
            searchable: false,
            developmentFixtureEmbeddings: true
        )
    }

    func activatePublication(indexVersionID: UUID) async throws -> RetrievalIndexSummaryDTO {
        activatedIndexIDs.append(indexVersionID)
        return publishedIndex
    }
}

private actor BlockingDocumentPublicationClient: DocumentProcessing {
    private var chunkingStarted = false
    private var releaseRequested = false
    private var continuation: CheckedContinuation<Void, Never>?

    let publishedIndex = RetrievalIndexSummaryDTO(
        schemaVersion: "rsi-atlas.retrieval-index-summary.v1",
        indexVersionID: indexVersionID,
        documentVersionID: documentVersionID,
        chunkSetID: parentChildChunkSetID,
        status: "active",
        denseCardinality: 2,
        lexicalCardinality: 2,
        exactIdentifierCardinality: 0,
        searchable: true,
        developmentFixtureEmbeddings: true
    )

    func waitForChunkingStart() async {
        while !chunkingStarted {
            await Task.yield()
        }
    }

    func releaseChunking() {
        releaseRequested = true
        continuation?.resume()
        continuation = nil
    }

    func startProcessing(acquisitionID: UUID) async throws -> DocumentProcessingStatus {
        try JSONDecoder().decode(
            DocumentProcessingStatus.self,
            from: Data(
                """
                {
                  "schema_version": "rsi-atlas.document-processing.status.v1",
                  "acquisition_id": "\(acquisitionID.uuidString.lowercased())",
                  "state": "canonicalized",
                  "parse_attempt_id": null,
                  "document_version_id": "\(documentVersionID)",
                  "canonical_content_hash": "\(String(repeating: "a", count: 64))",
                  "page_count": 1,
                  "warnings": [],
                  "failure_code": null
                }
                """.utf8
            )
        )
    }

    func processingStatus(acquisitionID: UUID) async throws -> DocumentProcessingStatus {
        try await startProcessing(acquisitionID: acquisitionID)
    }

    func canonicalPage(
        documentVersionID: String,
        pageNumber: Int
    ) async throws -> CanonicalPageEvidence {
        try JSONDecoder().decode(
            CanonicalPageEvidence.self,
            from: Data(
                """
                {
                  "schema_version": "rsi-atlas.canonical-page.v1",
                  "document_version_id": "\(documentVersionID)",
                  "page_number": \(pageNumber),
                  "raw_text": "Protocol evidence",
                  "normalized_text": "Protocol evidence",
                  "element_count": 0,
                  "elements": [],
                  "source_artifact_digest": "\(String(repeating: "b", count: 64))",
                  "canonical_content_hash": "\(String(repeating: "a", count: 64))",
                  "parser_name": "pypdf",
                  "parser_version": "6.14.2"
                }
                """.utf8
            )
        )
    }

    func startChunking(documentVersionID: String) async throws -> [ChunkSetSummaryDTO] {
        chunkingStarted = true
        if !releaseRequested {
            await withCheckedContinuation { continuation = $0 }
        }
        return [
            ChunkSetSummaryDTO(
                documentVersionID: documentVersionID,
                chunkSetID: parentChildChunkSetID,
                strategyID: "parent_child",
                chunkCount: 2
            ),
        ]
    }

    func startIndexing(chunkSetID: String) async throws -> RetrievalIndexSummaryDTO {
        RetrievalIndexSummaryDTO(
            schemaVersion: "rsi-atlas.retrieval-index-summary.v1",
            indexVersionID: indexVersionID,
            documentVersionID: documentVersionID,
            chunkSetID: chunkSetID,
            status: "staging",
            denseCardinality: 2,
            lexicalCardinality: 2,
            exactIdentifierCardinality: 0,
            searchable: false,
            developmentFixtureEmbeddings: true
        )
    }

    func activatePublication(indexVersionID: UUID) async throws -> RetrievalIndexSummaryDTO {
        publishedIndex
    }
}

private let acquisitionID = UUID(uuidString: "55555555-5555-4555-8555-555555555555")!
private let indexVersionID = UUID(uuidString: "77777777-7777-4777-8777-777777777777")!
private let documentVersionID = "canonical:" + String(repeating: "a", count: 64)
private let parentChildChunkSetID = "chunkset:" + String(repeating: "b", count: 64)
