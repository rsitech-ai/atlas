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

    @Test
    func decodesStrictActiveSubjectDocumentBinding() throws {
        let documents = try SubjectRecord.decoder.decode(
            [SubjectDocumentBinding].self,
            from: subjectDocumentFixtureData()
        )
        let document = try #require(documents.first)
        #expect(document.title == "Uniswap evidence")
        #expect(document.role == .primary)
        #expect(document.chunkCount == 8)

        let unknown = try #require(
            String(data: subjectDocumentFixtureData(), encoding: .utf8)
        ).replacingOccurrences(of: "\"binding_id\":", with: "\"unexpected\":true,\"binding_id\":")
        #expect(throws: DecodingError.self) {
            try SubjectRecord.decoder.decode(
                [SubjectDocumentBinding].self,
                from: Data(unknown.utf8)
            )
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

func subjectDocumentFixtureData() -> Data {
    Data(
        """
        [{
          "schema_version":"1.0.0",
          "context":{
            "tenant_id":"11111111-1111-4111-8111-111111111111",
            "workspace_id":"22222222-2222-4222-8222-222222222222",
            "actor_id":"33333333-3333-4333-8333-333333333333",
            "trace_id":"44444444-4444-4444-8444-444444444444"
          },
          "binding_id":"subjectdoc:dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd",
          "subject_id":"subject:55555555555545558555555555555555",
          "document_version_id":"canonical:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
          "chunk_set_id":"chunkset:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
          "index_version_id":"66666666-6666-4666-8666-666666666666",
          "publication_id":"publication:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
          "title":"Uniswap evidence",
          "source_filename":"Uniswap evidence.pdf",
          "chunk_count":8,
          "activated_at":"2026-08-03T18:00:00Z",
          "role":"primary",
          "resolution_confidence":1.0,
          "evidence_refs":["sha256:eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee"],
          "recorded_at":"2026-08-03T18:00:00Z"
        }]
        """.utf8
    )
}
