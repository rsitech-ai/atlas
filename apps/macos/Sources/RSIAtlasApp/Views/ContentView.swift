import RSIAtlasCore
import SwiftUI

struct ContentView: View {
    @State private var selection: WorkspaceDestination? = .commandCenter
    @AppStorage(VisibilityPreset.storageKey) private var visibilityPresetRawValue =
        VisibilityPreset.analyst.rawValue
    @State private var store: CommandCenterStore
    @State private var overviewStore: WorkspaceOverviewStore
    @State private var subjectStore: SubjectRegistryStore
    @State private var documentImportStore: DocumentImportStore
    @State private var documentProcessingStore: DocumentProcessingStore
    @State private var researchStore: ResearchCanvasStore
    @State private var comparisonStore: ComparisonTimelineStore
    @State private var chunkStore: ChunkInspectorStore

    init() {
        _selection = State(
            initialValue: QAPresentationOptions.current.initialDestination(
                overriding: .commandCenter
            )
        )
        let identity = LocalWorkspaceIdentity.loadOrCreate()
        store = CommandCenterStore(loader: EngineClient())
        overviewStore = WorkspaceOverviewStore(
            loader: WorkspaceOverviewClient(identity: identity)
        )
        subjectStore = SubjectRegistryStore(
            loader: SubjectRegistryClient(identity: identity)
        )
        documentImportStore = DocumentImportStore(
            client: DocumentImportClient(identity: identity)
        )
        documentProcessingStore = DocumentProcessingStore(
            client: DocumentProcessingClient(identity: identity)
        )
        researchStore = ResearchCanvasStore(
            client: ResearchWorkflowClient(identity: identity)
        )
        comparisonStore = ComparisonTimelineStore(
            client: ComparisonClient(identity: identity)
        )
        chunkStore = ChunkInspectorStore(
            client: ChunkInspectClient(identity: identity)
        )
    }

    var body: some View {
        NavigationSplitView {
            SidebarView(
                selection: $selection,
                visibilityPresetRawValue: $visibilityPresetRawValue
            )
                .navigationSplitViewColumnWidth(min: 190, ideal: 220, max: 280)
        } detail: {
            switch selection {
            case .commandCenter:
                CommandCenterView(store: store, overviewStore: overviewStore)
            case .protocolsAssets:
                SubjectRegistryView(store: subjectStore)
            case .evidence:
                EvidenceImportView(
                    store: documentImportStore,
                    processingStore: documentProcessingStore
                )
            case .research:
                ResearchCanvasView(
                    store: researchStore,
                    onOpenEvidence: { selection = .evidence },
                    onOpenChunks: {
                        if let documentID = researchStore.selectedDocument?.documentVersionID {
                            chunkStore.updateDocumentVersionID(documentID)
                        }
                        let preset = visibilityPreset.presetEnsuringVisibility(of: .chunks)
                        visibilityPresetRawValue = preset.rawValue
                        selection = .chunks
                    }
                )
            case .comparison:
                ComparisonTimelineView(store: comparisonStore)
            case .chunks:
                ChunkInspectorView(store: chunkStore)
            case nil:
                ContentUnavailableView(
                    "Choose a workspace",
                    systemImage: "sidebar.left",
                    description: Text("Select a destination from the sidebar.")
                )
            }
        }
        .navigationTitle(selection?.title ?? "RSI Atlas")
        .onAppear {
            selection = QAPresentationOptions.current.initialDestination(overriding: selection)
        }
        .onReceive(NotificationCenter.default.publisher(for: .rsiAtlasEngineReady)) { _ in
            Task {
                async let statusReload: Void = store.reload()
                async let overviewReload: Void = overviewStore.reload()
                async let subjectReload: Void = subjectStore.reload()
                _ = await (statusReload, overviewReload, subjectReload)
            }
        }
    }

    private var visibilityPreset: VisibilityPreset {
        VisibilityPreset.resolve(rawValue: visibilityPresetRawValue)
    }
}
