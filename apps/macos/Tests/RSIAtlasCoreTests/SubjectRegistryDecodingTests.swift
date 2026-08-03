import Foundation
import Testing

@testable import RSIAtlasCore

struct SubjectRegistryDecodingTests {
    @Test
    func decodesStrictSubjectIdentityFixture() throws {
        let subjects = try SubjectRecord.decoder.decode(
            [SubjectRecord].self,
            from: subjectFixtureData()
        )
        let subject = try #require(subjects.first)

        #expect(subject.subjectID == "subject:55555555555545558555555555555555")
        #expect(subject.subjectType == .protocol)
        #expect(subject.aliases == ["UNI Protocol"])
        #expect(subject.chainIdentifiers.first?.family == .evm)
        #expect(subject.resolutionDecision == .analystConfirmed)
    }

    @Test
    func rejectsUnknownFieldsAndNonUTCTimestamps() throws {
        let source = try #require(String(data: subjectFixtureData(), encoding: .utf8))
        let unknown = source.replacingOccurrences(
            of: "\"record_hash\":",
            with: "\"unexpected\": true, \"record_hash\":"
        )
        #expect(throws: DecodingError.self) {
            try SubjectRecord.decoder.decode([SubjectRecord].self, from: Data(unknown.utf8))
        }

        let nonUTC = source.replacingOccurrences(
            of: "2026-08-03T18:00:00Z",
            with: "2026-08-03T20:00:00+02:00"
        )
        #expect(throws: DecodingError.self) {
            try SubjectRecord.decoder.decode([SubjectRecord].self, from: Data(nonUTC.utf8))
        }
    }
}

func subjectFixtureData() throws -> Data {
    let url = try #require(
        Bundle.module.url(
            forResource: "subject_records_v1",
            withExtension: "json"
        )
    )
    return try Data(contentsOf: url)
}
