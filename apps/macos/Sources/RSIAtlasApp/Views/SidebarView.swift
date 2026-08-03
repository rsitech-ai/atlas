import SwiftUI

struct SidebarView: View {
    @Binding var selection: WorkspaceDestination?
    @Binding var visibilityPresetRawValue: String

    private var visibilityPreset: VisibilityPreset {
        VisibilityPreset.resolve(rawValue: visibilityPresetRawValue)
    }

    var body: some View {
        List(selection: $selection) {
            Section {
                Picker("Visibility", selection: $visibilityPresetRawValue) {
                    ForEach(VisibilityPreset.allCases) { preset in
                        Text(preset.title).tag(preset.rawValue)
                    }
                }
                .pickerStyle(.menu)
                .accessibilityIdentifier(VisibilityPreset.accessibilityIdentifier)
                .accessibilityValue(visibilityPreset.scopeSummary)
                .help(visibilityPreset.scopeSummary)
            } footer: {
                Text(visibilityPreset.scopeSummary)
            }

            Section("Workspaces") {
                ForEach(visibilityPreset.destinations) { destination in
                    Label(destination.title, systemImage: destination.systemImage)
                        .tag(destination)
                }
            }
        }
        .listStyle(.sidebar)
        .navigationTitle("RSI Atlas")
        .accessibilityLabel("RSI Atlas workspaces")
        .onAppear {
            normalizeVisibility(visibilityPresetRawValue)
        }
        .onChange(of: visibilityPresetRawValue) { _, newValue in
            normalizeVisibility(newValue)
        }
        .onChange(of: selection) { _, newValue in
            selection = visibilityPreset.normalizedSelection(newValue)
        }
    }

    private func normalizeVisibility(_ rawValue: String) {
        let resolved = VisibilityPreset.resolve(rawValue: rawValue)
        if visibilityPresetRawValue != resolved.rawValue {
            visibilityPresetRawValue = resolved.rawValue
        }
        selection = resolved.normalizedSelection(selection)
    }
}
