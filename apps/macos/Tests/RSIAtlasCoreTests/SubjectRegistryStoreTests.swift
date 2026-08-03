import Foundation
import Testing

@testable import RSIAtlasCore

struct SubjectRegistryStoreTests {
    @Test @MainActor
    func reloadAndSelectionPublishLatestSnapshotWhileRefreshFailurePreservesData() async throws {
        let subject = try #require(
            SubjectRecord.decoder.decode([SubjectRecord].self, from: subjectFixtureData()).first
        )
        let first = SubjectRegistrySnapshot(
            subjects: [subject],
            selectedSubjectID: subject.subjectID,
            relationships: .empty,
            documents: .empty,
            research: .empty,
            alerts: .empty,
            market: .empty,
            chain: .empty,
            claims: .empty,
            contradictions: .empty
        )
        let loader = ControlledSubjectLoader()
        let store = SubjectRegistryStore(loader: loader)

        let initial = Task { await store.reload() }
        await loader.waitUntilRequestCount(1)
        await loader.completeRequest(at: 0, with: .success(first))
        await initial.value
        #expect(store.state == .loaded(snapshot: first, isRefreshing: false, refreshFailure: nil))

        let refresh = Task { await store.reload() }
        await loader.waitUntilRequestCount(2)
        await loader.completeRequest(at: 1, with: .failure(EngineClientError.httpStatus(503)))
        await refresh.value
        #expect(
            store.state
                == .loaded(
                    snapshot: first,
                    isRefreshing: false,
                    refreshFailure: .httpStatus(503)
                )
        )
    }

    @Test @MainActor
    func cancellationReturnsToIdleAndNewestSelectionWins() async throws {
        let cancelling = SubjectRegistryStore(loader: CancellingSubjectLoader())
        await cancelling.reload()
        #expect(cancelling.state == .idle)

        let subject = try #require(
            SubjectRecord.decoder.decode([SubjectRecord].self, from: subjectFixtureData()).first
        )
        let snapshot = SubjectRegistrySnapshot(
            subjects: [subject],
            selectedSubjectID: subject.subjectID,
            relationships: .empty,
            documents: .empty,
            research: .empty,
            alerts: .empty,
            market: .empty,
            chain: .empty,
            claims: .empty,
            contradictions: .empty
        )
        let loader = ControlledSubjectLoader()
        let store = SubjectRegistryStore(loader: loader)
        let older = Task { await store.reload() }
        await loader.waitUntilRequestCount(1)
        let newer = Task { await store.select(subjectID: subject.subjectID) }
        await loader.waitUntilRequestCount(2)
        await loader.completeRequest(at: 1, with: .success(snapshot))
        await newer.value
        await loader.completeRequest(at: 0, with: .failure(EngineClientError.invalidResponse))
        await older.value
        #expect(store.state == .loaded(snapshot: snapshot, isRefreshing: false, refreshFailure: nil))
    }
}

private struct CancellingSubjectLoader: SubjectRegistryLoading {
    func loadRegistry(preferredSubjectID: String?) async throws -> SubjectRegistrySnapshot {
        throw CancellationError()
    }
}

private actor ControlledSubjectLoader: SubjectRegistryLoading {
    private var continuations: [CheckedContinuation<SubjectRegistrySnapshot, any Error>] = []

    func loadRegistry(preferredSubjectID: String?) async throws -> SubjectRegistrySnapshot {
        try await withCheckedThrowingContinuation { continuation in
            continuations.append(continuation)
        }
    }

    func waitUntilRequestCount(_ expectedCount: Int) async {
        while continuations.count < expectedCount {
            await Task.yield()
        }
    }

    func completeRequest(
        at index: Int,
        with result: Result<SubjectRegistrySnapshot, any Error>
    ) {
        switch result {
        case let .success(snapshot):
            continuations[index].resume(returning: snapshot)
        case let .failure(error):
            continuations[index].resume(throwing: error)
        }
    }
}
