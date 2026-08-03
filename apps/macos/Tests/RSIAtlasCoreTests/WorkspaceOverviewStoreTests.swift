import Foundation
import Testing

@testable import RSIAtlasCore

struct WorkspaceOverviewStoreTests {
    @Test @MainActor
    func initialReloadPublishesOverviewAndRefreshFailurePreservesIt() async throws {
        let overview = try fixtureOverview()
        let loader = ControlledOverviewLoader()
        let store = WorkspaceOverviewStore(loader: loader)

        let initial = Task { await store.reload() }
        await loader.waitUntilRequestCount(1)
        await loader.completeRequest(at: 0, with: .success(overview))
        await initial.value
        #expect(store.state == .loaded(overview: overview, isRefreshing: false, refreshFailure: nil))

        let refresh = Task { await store.reload() }
        await loader.waitUntilRequestCount(2)
        #expect(store.state == .loaded(overview: overview, isRefreshing: true, refreshFailure: nil))
        await loader.completeRequest(at: 1, with: .failure(EngineClientError.httpStatus(503)))
        await refresh.value

        #expect(
            store.state
                == .loaded(
                    overview: overview,
                    isRefreshing: false,
                    refreshFailure: .httpStatus(503)
                )
        )
    }

    @Test @MainActor
    func initialCancellationReturnsToIdle() async {
        let store = WorkspaceOverviewStore(loader: CancellingOverviewLoader())

        await store.reload()

        #expect(store.state == .idle)
    }

    @Test @MainActor
    func olderRequestCannotOverwriteNewerResult() async throws {
        let overview = try fixtureOverview()
        let loader = ControlledOverviewLoader()
        let store = WorkspaceOverviewStore(loader: loader)
        let older = Task { await store.reload() }
        await loader.waitUntilRequestCount(1)
        let newer = Task { await store.reload() }
        await loader.waitUntilRequestCount(2)

        await loader.completeRequest(at: 1, with: .success(overview))
        await newer.value
        await loader.completeRequest(at: 0, with: .failure(EngineClientError.invalidResponse))
        await older.value

        #expect(store.state == .loaded(overview: overview, isRefreshing: false, refreshFailure: nil))
    }
}

private struct CancellingOverviewLoader: WorkspaceOverviewLoading {
    func loadOverview() async throws -> CommandCenterOverview {
        throw CancellationError()
    }
}

private actor ControlledOverviewLoader: WorkspaceOverviewLoading {
    private var continuations: [CheckedContinuation<CommandCenterOverview, any Error>] = []

    func loadOverview() async throws -> CommandCenterOverview {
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
        with result: Result<CommandCenterOverview, any Error>
    ) {
        switch result {
        case let .success(overview):
            continuations[index].resume(returning: overview)
        case let .failure(error):
            continuations[index].resume(throwing: error)
        }
    }
}
