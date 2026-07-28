import RSIAtlasCore
import SwiftUI

struct ComparisonTimelineView: View {
    @Bindable var store: ComparisonTimelineStore

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                VStack(alignment: .leading, spacing: 8) {
                    Text("Comparison")
                        .font(.largeTitle.weight(.semibold))
                    Text("Timeline events and a lightweight comparison matrix shell over local observations.")
                        .foregroundStyle(.secondary)
                }
                Spacer()
                Button("Refresh") {
                    Task { await store.refresh() }
                }
                .disabled(store.isBusy)
                .accessibilityIdentifier("comparison.refresh")
            }
            .padding(24)
            Divider()
            Text(store.statusMessage)
                .foregroundStyle(.secondary)
                .padding(16)
                .accessibilityIdentifier("comparison.status")
            Divider()
            matrixShell
            Divider()
            if store.events.isEmpty {
                ContentUnavailableView(
                    "No timeline events",
                    systemImage: "rectangle.split.2x1",
                    description: Text("Import collector fixtures, then refresh.")
                )
                .accessibilityIdentifier("comparison.timeline.empty")
            } else {
                List(store.events) { event in
                    VStack(alignment: .leading, spacing: 4) {
                        Text(event.summary)
                        Text("\(event.eventKind) · \(event.subjectID) · \(event.eventTime)")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                        if let observationID = event.observationID {
                            Text(observationID)
                                .font(.caption2)
                                .foregroundStyle(.tertiary)
                        }
                    }
                }
                .accessibilityIdentifier("comparison.timeline.list")
            }
        }
        .task { await store.refresh() }
        .accessibilityIdentifier("comparison.timeline")
    }

    private var matrixShell: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Comparison Matrix")
                .font(.headline)
            Text("Observations loaded: \(store.observationCount). Full cross-axis matrix cells remain engine-backed; this shell surfaces count and timeline linkage.")
                .font(.caption)
                .foregroundStyle(.secondary)
            LabeledContent("Timeline events", value: "\(store.events.count)")
        }
        .padding(16)
        .accessibilityIdentifier("comparison.matrix")
    }
}

struct ChunkInspectorView: View {
    @Bindable var store: ChunkInspectorStore

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            VStack(alignment: .leading, spacing: 8) {
                Text("Chunk Inspector")
                    .font(.largeTitle.weight(.semibold))
                Text("List and inspect chunk sets for a canonical document version over authenticated local IPC.")
                    .foregroundStyle(.secondary)
            }
            .padding(24)
            Divider()
            HStack {
                TextField("canonical:…", text: Binding(
                    get: { store.documentVersionID },
                    set: { store.updateDocumentVersionID($0) }
                ))
                Button("List chunk sets") {
                    Task { await store.loadSummaries() }
                }
                .disabled(store.isBusy || store.documentVersionID.isEmpty)
                .accessibilityIdentifier("chunks.list")
            }
            .padding(16)
            Text(store.statusMessage)
                .foregroundStyle(.secondary)
                .padding(.horizontal, 16)
                .accessibilityIdentifier("chunks.status")
            Divider()
            HSplitView {
                List(store.summaries) { summary in
                    Button {
                        Task { await store.open(summary) }
                    } label: {
                        VStack(alignment: .leading, spacing: 4) {
                            Text(summary.strategyID)
                            Text("\(summary.chunkCount) chunks · \(summary.chunkSetID)")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                    }
                    .buttonStyle(.plain)
                }
                .frame(minWidth: 240)
                .accessibilityIdentifier("chunks.summaries")

                if let selected = store.selected {
                    List(Array(selected.chunks.enumerated()), id: \.offset) { index, chunk in
                        VStack(alignment: .leading, spacing: 4) {
                            Text("Chunk \(index + 1)")
                                .font(.headline)
                            Text(chunkPreview(chunk))
                                .lineLimit(6)
                        }
                    }
                    .accessibilityIdentifier("chunks.detail")
                } else {
                    ContentUnavailableView(
                        "Select a chunk set",
                        systemImage: "square.stack.3d.up",
                        description: Text("Choose a strategy from the list.")
                    )
                    .accessibilityIdentifier("chunks.inspector.empty")
                }
            }
        }
        .accessibilityIdentifier("chunks.inspector")
    }

    private func chunkPreview(_ chunk: [String: JSONValue]) -> String {
        for key in ["text", "raw_text", "text_preview", "content"] {
            if case let .string(text)? = chunk[key] {
                return text
            }
        }
        return "fields: \(chunk.keys.sorted().joined(separator: ", "))"
    }
}
