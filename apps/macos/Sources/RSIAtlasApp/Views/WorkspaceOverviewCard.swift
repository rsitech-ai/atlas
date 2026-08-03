import SwiftUI

struct WorkspaceOverviewCard: View {
    let presentation: WorkspaceOverviewCardPresentation

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Label(presentation.title, systemImage: presentation.systemImage)
                .font(.headline)
                .foregroundStyle(presentation.emphasis.tint)
            Text(presentation.value)
                .font(.title3.weight(.semibold))
            Text(presentation.detail)
                .font(.callout)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            if let latestEvidenceAt = presentation.latestEvidenceAt {
                Text("Latest \(latestEvidenceAt.formatted(date: .abbreviated, time: .shortened))")
                    .font(.caption)
                    .foregroundStyle(.tertiary)
            }
        }
        .frame(maxWidth: .infinity, minHeight: 116, alignment: .topLeading)
        .padding(14)
        .background(.secondary.opacity(0.08), in: RoundedRectangle(cornerRadius: 12))
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(presentation.accessibilityLabel)
        .accessibilityIdentifier(presentation.accessibilityIdentifier)
    }
}

private extension WorkspaceOverviewCardEmphasis {
    var tint: Color {
        switch self {
        case .standard:
            .accentColor
        case .warning:
            .orange
        case .critical:
            .red
        case .unavailable:
            .secondary
        }
    }
}
