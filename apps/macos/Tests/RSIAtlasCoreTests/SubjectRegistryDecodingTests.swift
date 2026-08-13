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

    @Test
    func decodesStrictSubjectResearchAndAlertProjections() throws {
        let research = try SubjectRecord.decoder.decode(
            [SubjectResearchRecord].self,
            from: subjectResearchFixtureData()
        )
        let alert = try SubjectRecord.decoder.decode(
            [SubjectAlertRecord].self,
            from: subjectAlertFixtureData()
        )

        #expect(research.first?.title == "Protocol risk review")
        #expect(research.first?.step == .awaitingHuman)
        #expect(alert.first?.severity == .high)
        #expect(alert.first?.status == .validated)

        let unknown = String(decoding: subjectAlertFixtureData(), as: UTF8.self)
            .replacingOccurrences(of: "\"alert_id\":", with: "\"unexpected\":true,\"alert_id\":")
        #expect(throws: DecodingError.self) {
            try SubjectRecord.decoder.decode([SubjectAlertRecord].self, from: Data(unknown.utf8))
        }
    }

    @Test
    func decodesStrictSubjectMarketAndChainProjections() throws {
        let market = try SubjectRecord.decoder.decode(
            [SubjectMarketRecord].self,
            from: subjectMarketFixtureData()
        )
        let chain = try SubjectRecord.decoder.decode(
            [SubjectChainRecord].self,
            from: subjectChainFixtureData()
        )

        #expect(market.first?.venueSymbol == "BTC-USD")
        #expect(market.first?.last == "64000.50")
        #expect(market.first?.quality == .valid)
        #expect(chain.first?.network == "evm:1")
        #expect(chain.first?.height == 20_000_000)
        #expect(chain.first?.measurementName == .gasUsed)

        let unknown = String(decoding: subjectMarketFixtureData(), as: UTF8.self)
            .replacingOccurrences(
                of: "\"observation_id\":",
                with: "\"unexpected\":true,\"observation_id\":"
            )
        #expect(throws: DecodingError.self) {
            try SubjectRecord.decoder.decode([SubjectMarketRecord].self, from: Data(unknown.utf8))
        }
    }

    @Test
    func decodesStrictSubjectGovernanceAndDevelopmentProjections() throws {
        let governance = try SubjectRecord.decoder.decode(
            [SubjectGovernanceRecord].self,
            from: subjectGovernanceFixtureData()
        )
        let development = try SubjectRecord.decoder.decode(
            [SubjectDevelopmentRecord].self,
            from: subjectDevelopmentFixtureData()
        )

        #expect(governance.first?.proposalID == "prop-42")
        #expect(governance.first?.status == .executed)
        #expect(governance.first?.participationBPS == 4_200)
        #expect(development.first?.repository == "rsi/atlas")
        #expect(development.first?.eventType == .release)
        #expect(development.first?.ref == "v0.1.0")

        let mismatched = String(decoding: subjectDevelopmentFixtureData(), as: UTF8.self)
            .replacingOccurrences(of: "\"source_family\":\"github\"", with: "\"source_family\":\"market\"")
        #expect(throws: DecodingError.self) {
            try SubjectRecord.decoder.decode(
                [SubjectDevelopmentRecord].self,
                from: Data(mismatched.utf8)
            )
        }
    }

    @Test
    func decodesStrictSubjectClaimAndContradictionProjections() throws {
        let claims = try SubjectRecord.decoder.decode(
            [SubjectClaimRecord].self,
            from: subjectClaimFixtureData()
        )
        let contradictions = try SubjectRecord.decoder.decode(
            [SubjectContradictionRecord].self,
            from: subjectContradictionFixtureData()
        )

        #expect(claims.first?.statement == "Protocol fees increased after the upgrade.")
        #expect(claims.first?.workflowStep == .awaitingHuman)
        #expect(claims.first?.reviewAction == .approveWithQualification)
        #expect(claims.first?.directSupportCitationIDs.count == 1)
        #expect(contradictions.first?.contradictoryChunkIDs.count == 1)

        let repeatedGraph = String(decoding: subjectClaimFixtureData(), as: UTF8.self)
            .replacingOccurrences(
                of: "77777777-7777-4777-8777-777777777777",
                with: "88888888-8888-4888-8888-888888888888"
            )
            .replacingOccurrences(
                of: "report:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                with: "report:9999999999999999999999999999999999999999999999999999999999999999"
            )
        let repeated = try SubjectRecord.decoder.decode(
            [SubjectClaimRecord].self,
            from: Data(repeatedGraph.utf8)
        )
        #expect(claims.first?.assertionID == repeated.first?.assertionID)
        #expect(claims.first?.id != repeated.first?.id)

        let invented = String(decoding: subjectContradictionFixtureData(), as: UTF8.self)
            .replacingOccurrences(
                of: "\"contradictory_chunk_ids\":[\"chunk:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc\"]",
                with: "\"contradictory_chunk_ids\":[]"
            )
        #expect(throws: DecodingError.self) {
            try SubjectRecord.decoder.decode(
                [SubjectContradictionRecord].self,
                from: Data(invented.utf8)
            )
        }
    }

    @Test
    func decodesStrictSubjectSpecialistAnalysisProjection() throws {
        let records = try SubjectRecord.decoder.decode(
            [SubjectSpecialistAnalysisRecord].self,
            from: subjectSpecialistAnalysisFixtureData()
        )
        let record = try #require(records.first)

        #expect(record.specialistType == .tokenomics)
        #expect(record.completionStatus == .partiallySupported)
        #expect(record.missingEvidence == ["Current holder distribution."])
        #expect(record.reviewAction == .approveWithQualification)

        let mismatched = String(decoding: subjectSpecialistAnalysisFixtureData(), as: UTF8.self)
            .replacingOccurrences(of: "\"specialist_type\":\"tokenomics\"", with: "\"specialist_type\":\"development\"")
        #expect(throws: DecodingError.self) {
            try SubjectRecord.decoder.decode(
                [SubjectSpecialistAnalysisRecord].self,
                from: Data(mismatched.utf8)
            )
        }
    }
}

func subjectSpecialistAnalysisFixtureData() -> Data {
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
          "subject_id":"subject:55555555555545558555555555555555",
          "workflow_id":"77777777-7777-4777-8777-777777777777",
          "workflow_step":"completed",
          "finding_id":"finding:8888888888888888888888888888888888888888888888888888888888888888",
          "specialist_type":"tokenomics",
          "answer":"Supply is capped, subject to the documented vesting schedule.",
          "completion_status":"partially_supported",
          "confidence":0.72,
          "supporting_chunk_ids":["chunk:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"],
          "contradictory_chunk_ids":[],
          "assumptions":["Published schedule remains operative."],
          "uncertainties":["Two allocations need chain reconciliation."],
          "missing_evidence":["Current holder distribution."],
          "report_id":"report:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
          "report_version":3,
          "report_outcome":"await_analyst_review",
          "review_action":"approve_with_qualification",
          "recorded_at":"2026-08-03T18:00:00Z"
        }]
        """.utf8
    )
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

func subjectResearchFixtureData() -> Data {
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
          "subject_id":"subject:55555555555545558555555555555555",
          "workflow_id":"77777777-7777-4777-8777-777777777777",
          "query_id":"88888888-8888-4888-8888-888888888888",
          "title":"Protocol risk review",
          "step":"awaiting_human",
          "report_id":"report:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
          "updated_at":"2026-08-03T18:00:00Z",
          "document_version_ids":["canonical:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"]
        }]
        """.utf8
    )
}

func subjectAlertFixtureData() -> Data {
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
          "subject_id":"subject:55555555555545558555555555555555",
          "source_subject_id":"instrument:btc-usd",
          "alert_id":"alert:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
          "rule_id":"rule:price_threshold",
          "severity":"high",
          "status":"validated",
          "detected_at":"2026-08-03T18:00:00Z",
          "event_time":"2026-08-03T17:59:00Z",
          "change_summary":"Price crossed the configured threshold.",
          "affected_report_ids":["report:dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd"]
        }]
        """.utf8
    )
}

func subjectMarketFixtureData() -> Data {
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
          "subject_id":"subject:55555555555545558555555555555555",
          "source_subject_id":"instrument:btc-usd",
          "observation_id":"observation:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
          "observation_type":"market_tick",
          "source_family":"market",
          "quality":"valid",
          "provider_quality":"single_source",
          "event_time":"2026-08-03T17:59:00Z",
          "available_time":"2026-08-03T18:00:00Z",
          "venue":"fixture",
          "venue_symbol":"BTC-USD",
          "base":"BTC",
          "quote":"USD",
          "instrument_type":"spot",
          "sequence":42,
          "bid":"64000.00",
          "ask":"64001.00",
          "last":"64000.50"
        }]
        """.utf8
    )
}

func subjectChainFixtureData() -> Data {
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
          "subject_id":"subject:55555555555545558555555555555555",
          "source_subject_id":"protocol:uniswap",
          "observation_id":"observation:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
          "observation_type":"evm_block",
          "source_family":"evm",
          "quality":"valid",
          "provider_quality":"single_source",
          "event_time":"2026-08-03T17:59:00Z",
          "available_time":"2026-08-03T18:00:00Z",
          "finality":"finalized",
          "network":"evm:1",
          "height":20000000,
          "block_reference":"0xbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
          "transaction_count":120,
          "measurement_name":"gas_used",
          "measurement_value":"15000000"
        }]
        """.utf8
    )
}

func subjectGovernanceFixtureData() -> Data {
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
          "subject_id":"subject:55555555555545558555555555555555",
          "source_subject_id":"protocol:uniswap",
          "observation_id":"observation:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
          "observation_type":"governance_proposal",
          "source_family":"governance",
          "quality":"valid",
          "provider_quality":"single_source",
          "event_time":"2026-08-03T17:59:00Z",
          "available_time":"2026-08-03T18:00:00Z",
          "proposal_id":"prop-42",
          "on_chain_execution_id":"0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
          "off_chain_discussion_id":"forum-42",
          "status":"executed",
          "quorum_reached":true,
          "participation_bps":4200
        }]
        """.utf8
    )
}

func subjectDevelopmentFixtureData() -> Data {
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
          "subject_id":"subject:55555555555545558555555555555555",
          "source_subject_id":"repo:rsi/atlas",
          "observation_id":"observation:dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd",
          "observation_type":"github_release",
          "source_family":"github",
          "quality":"valid",
          "provider_quality":"single_source",
          "event_time":"2026-08-03T17:59:00Z",
          "available_time":"2026-08-03T18:00:00Z",
          "repository":"rsi/atlas",
          "event_type":"release",
          "cursor":"cursor-42",
          "rate_limit_remaining":4999,
          "rate_limit_reset_at":"2026-08-03T19:00:00Z",
          "ref":"v0.1.0",
          "is_bot":false
        }]
        """.utf8
    )
}

func subjectClaimFixtureData() -> Data {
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
          "subject_id":"subject:55555555555545558555555555555555",
          "workflow_id":"77777777-7777-4777-8777-777777777777",
          "workflow_step":"awaiting_human",
          "report_id":"report:dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd",
          "report_version":3,
          "report_outcome":"await_analyst_review",
          "assertion_id":"assertion:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
          "statement":"Protocol fees increased after the upgrade.",
          "is_interpretation":false,
          "confidence":0.8,
          "supporting_chunk_ids":["chunk:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"],
          "direct_support_citation_ids":["citation:eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee"],
          "contradictory_chunk_ids":["chunk:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"],
          "contradiction_citation_ids":["citation:ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"],
          "review_action":"approve_with_qualification",
          "recorded_at":"2026-08-03T18:00:00Z"
        }]
        """.utf8
    )
}

func subjectContradictionFixtureData() -> Data {
    Data(
        String(decoding: subjectClaimFixtureData(), as: UTF8.self)
            .replacingOccurrences(
                of: "\"direct_support_citation_ids\":[\"citation:eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee\"],",
                with: ""
            )
            .utf8
    )
}
