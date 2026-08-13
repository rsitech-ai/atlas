import Foundation
import Testing

@testable import RSIAtlasApp
@testable import RSIAtlasCore

struct SubjectRegistryPresentationTests {
    @Test
    func everyNormativeAuthorityUsesDynamicGovernedEvidence() {
        let cards = SubjectDossierCategoryPresentation.cards

        #expect(cards.isEmpty)
    }

    @Test
    func relationshipAndRegistryCopyDistinguishEmptyFromUnavailable() {
        #expect(SubjectRelationshipPresentation.value(for: .empty) == "No relationships")
        #expect(SubjectRelationshipPresentation.value(for: .unavailable) == "Unavailable")
        #expect(SubjectRegistryAccessibility.loading == "subjects.loading")
        #expect(SubjectRegistryAccessibility.empty == "subjects.empty")
        #expect(SubjectRegistryAccessibility.failure == "subjects.failure")
        #expect(SubjectRegistryAccessibility.stale == "subjects.stale")
        #expect(SubjectRegistryAccessibility.retry == "subjects.retry")
    }

    @Test
    func relationshipLabelsPreserveDirectionFromTheSelectedSubject() {
        #expect(
            SubjectRelationshipPresentation.directionLabel(
                type: .operatesOn,
                selectedIsSource: true
            ) == "Operates on"
        )
        #expect(
            SubjectRelationshipPresentation.directionLabel(
                type: .operatesOn,
                selectedIsSource: false
            ) == "Operated on by"
        )
        #expect(
            SubjectRelationshipPresentation.directionLabel(
                type: .governedBy,
                selectedIsSource: false
            ) == "Governs"
        )
        #expect(
            SubjectRelationshipPresentation.directionLabel(
                type: .competesWith,
                selectedIsSource: false
            ) == "Competes with"
        )
    }

    @Test
    func documentCopyDistinguishesActiveEmptyAndUnavailableAuthority() throws {
        #expect(SubjectDocumentPresentation.value(for: .empty) == "No linked documents")
        #expect(SubjectDocumentPresentation.value(for: .unavailable) == "Unavailable")
        #expect(
            SubjectDocumentPresentation.value(
                for: .available(
                    try SubjectRecord.decoder.decode(
                        [SubjectDocumentBinding].self,
                        from: presentationSubjectDocumentData()
                    )
                )
            ) == "1 active document"
        )
    }

    @Test
    func researchAndAlertCopyDistinguishLinkedEmptyAndUnavailableAuthority() throws {
        #expect(SubjectResearchPresentation.value(for: .empty) == "No linked research")
        #expect(SubjectResearchPresentation.value(for: .unavailable) == "Unavailable")
        #expect(SubjectAlertPresentation.value(for: .empty) == "No linked alerts")
        #expect(SubjectAlertPresentation.value(for: .unavailable) == "Unavailable")

        let research = try SubjectRecord.decoder.decode(
            [SubjectResearchRecord].self,
            from: presentationSubjectResearchData()
        )
        let alerts = try SubjectRecord.decoder.decode(
            [SubjectAlertRecord].self,
            from: presentationSubjectAlertData()
        )
        #expect(SubjectResearchPresentation.value(for: .available(research)) == "1 workflow")
        #expect(SubjectAlertPresentation.value(for: .available(alerts)) == "1 alert")
    }

    @Test
    func marketAndChainCopyDistinguishEmptyFromUnavailableAuthority() {
        #expect(
            SubjectMarketPresentation.value(for: .empty) == "No linked market observations"
        )
        #expect(SubjectMarketPresentation.value(for: .unavailable) == "Unavailable")
        #expect(
            SubjectChainPresentation.value(for: .empty) == "No linked chain observations"
        )
        #expect(SubjectChainPresentation.value(for: .unavailable) == "Unavailable")
        #expect(SubjectClaimPresentation.value(for: .empty) == "No linked claims")
        #expect(SubjectClaimPresentation.value(for: .unavailable) == "Unavailable")
        #expect(
            SubjectContradictionPresentation.value(for: .empty) == "No explicit contradictions"
        )
        #expect(SubjectContradictionPresentation.value(for: .unavailable) == "Unavailable")
        #expect(SubjectGovernancePresentation.value(for: .empty) == "No linked governance")
        #expect(SubjectGovernancePresentation.value(for: .unavailable) == "Unavailable")
        #expect(SubjectDevelopmentPresentation.value(for: .empty) == "No linked development")
        #expect(SubjectDevelopmentPresentation.value(for: .unavailable) == "Unavailable")
        #expect(
            SubjectSpecialistPresentation.value(for: .empty, type: .tokenomics)
                == "No linked tokenomics analysis"
        )
        #expect(
            SubjectSpecialistPresentation.value(for: .unavailable, type: .security)
                == "Unavailable"
        )
    }

    @Test
    func dynamicDossierAuthoritiesPlaceAvailableRecordsBeforeEmptyAndUnavailable() throws {
        let alerts = try SubjectRecord.decoder.decode(
            [SubjectAlertRecord].self,
            from: presentationSubjectAlertData()
        )
        let market = try SubjectRecord.decoder.decode(
            [SubjectMarketRecord].self,
            from: presentationSubjectMarketData()
        )
        let governance = try SubjectRecord.decoder.decode(
            [SubjectGovernanceRecord].self,
            from: presentationSubjectGovernanceData()
        )
        let development = try SubjectRecord.decoder.decode(
            [SubjectDevelopmentRecord].self,
            from: presentationSubjectDevelopmentData()
        )
        let tokenomics = try SubjectRecord.decoder.decode(
            [SubjectSpecialistAnalysisRecord].self,
            from: presentationSubjectSpecialistData()
        )

        let order = SubjectDynamicAuthorityPresentation.ordered(
            alerts: .available(alerts),
            research: .empty,
            market: .available(market),
            chain: .unavailable,
            governance: .available(governance),
            development: .available(development),
            tokenomics: .available(tokenomics),
            security: .empty,
            treasury: .unavailable,
            claims: .empty,
            contradictions: .unavailable
        )

        #expect(order == [
            .alerts,
            .market,
            .governance,
            .development,
            .tokenomics,
            .research,
            .chain,
            .security,
            .treasury,
            .claims,
            .contradictions,
        ])
    }
}

private func presentationSubjectSpecialistData() -> Data {
    Data(
        """
        [{"schema_version":"1.0.0","context":{"tenant_id":"11111111-1111-4111-8111-111111111111","workspace_id":"22222222-2222-4222-8222-222222222222","actor_id":"33333333-3333-4333-8333-333333333333","trace_id":"44444444-4444-4444-8444-444444444444"},"subject_id":"subject:55555555555545558555555555555555","workflow_id":"77777777-7777-4777-8777-777777777777","workflow_step":"completed","finding_id":"finding:8888888888888888888888888888888888888888888888888888888888888888","specialist_type":"tokenomics","answer":"Supply is capped.","completion_status":"supported","confidence":0.8,"supporting_chunk_ids":["chunk:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"],"contradictory_chunk_ids":[],"assumptions":[],"uncertainties":[],"missing_evidence":[],"report_id":"report:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","report_version":1,"report_outcome":"await_analyst_review","review_action":"approve_with_qualification","recorded_at":"2026-08-03T18:00:00Z"}]
        """.utf8
    )
}

private func presentationSubjectDocumentData() -> Data {
    Data(
        """
        [{"schema_version":"1.0.0","context":{"tenant_id":"11111111-1111-4111-8111-111111111111","workspace_id":"22222222-2222-4222-8222-222222222222","actor_id":"33333333-3333-4333-8333-333333333333","trace_id":"44444444-4444-4444-8444-444444444444"},"binding_id":"subjectdoc:dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd","subject_id":"subject:55555555555545558555555555555555","document_version_id":"canonical:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","chunk_set_id":"chunkset:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","index_version_id":"66666666-6666-4666-8666-666666666666","publication_id":"publication:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc","title":"Uniswap evidence","source_filename":"Uniswap evidence.pdf","chunk_count":8,"activated_at":"2026-08-03T18:00:00Z","role":"primary","resolution_confidence":1.0,"evidence_refs":["sha256:eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee"],"recorded_at":"2026-08-03T18:00:00Z"}]
        """.utf8
    )
}

private func presentationSubjectResearchData() -> Data {
    Data(
        """
        [{"schema_version":"1.0.0","context":{"tenant_id":"11111111-1111-4111-8111-111111111111","workspace_id":"22222222-2222-4222-8222-222222222222","actor_id":"33333333-3333-4333-8333-333333333333","trace_id":"44444444-4444-4444-8444-444444444444"},"subject_id":"subject:55555555555545558555555555555555","workflow_id":"77777777-7777-4777-8777-777777777777","query_id":"88888888-8888-4888-8888-888888888888","title":"Protocol risk review","step":"awaiting_human","report_id":"report:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","updated_at":"2026-08-03T18:00:00Z","document_version_ids":["canonical:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"]}]
        """.utf8
    )
}

private func presentationSubjectAlertData() -> Data {
    Data(
        """
        [{"schema_version":"1.0.0","context":{"tenant_id":"11111111-1111-4111-8111-111111111111","workspace_id":"22222222-2222-4222-8222-222222222222","actor_id":"33333333-3333-4333-8333-333333333333","trace_id":"44444444-4444-4444-8444-444444444444"},"subject_id":"subject:55555555555545558555555555555555","source_subject_id":"instrument:btc-usd","alert_id":"alert:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc","rule_id":"rule:price_threshold","severity":"high","status":"validated","detected_at":"2026-08-03T18:00:00Z","event_time":"2026-08-03T17:59:00Z","change_summary":"Price crossed the configured threshold.","affected_report_ids":[]}]
        """.utf8
    )
}

private func presentationSubjectMarketData() -> Data {
    Data(
        """
        [{"schema_version":"1.0.0","context":{"tenant_id":"11111111-1111-4111-8111-111111111111","workspace_id":"22222222-2222-4222-8222-222222222222","actor_id":"33333333-3333-4333-8333-333333333333","trace_id":"44444444-4444-4444-8444-444444444444"},"subject_id":"subject:55555555555545558555555555555555","source_subject_id":"instrument:btc-usd","observation_id":"observation:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","observation_type":"market_tick","source_family":"market","quality":"valid","provider_quality":"single_source","event_time":"2026-08-03T17:59:00Z","available_time":"2026-08-03T18:00:00Z","venue":"fixture","venue_symbol":"BTC-USD","base":"BTC","quote":"USD","instrument_type":"spot","sequence":42,"bid":"64000.00","ask":"64001.00","last":"64000.50"}]
        """.utf8
    )
}

private func presentationSubjectGovernanceData() -> Data {
    Data(
        """
        [{"schema_version":"1.0.0","context":{"tenant_id":"11111111-1111-4111-8111-111111111111","workspace_id":"22222222-2222-4222-8222-222222222222","actor_id":"33333333-3333-4333-8333-333333333333","trace_id":"44444444-4444-4444-8444-444444444444"},"subject_id":"subject:55555555555545558555555555555555","source_subject_id":"protocol:uniswap","observation_id":"observation:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc","observation_type":"governance_proposal","source_family":"governance","quality":"valid","provider_quality":"single_source","event_time":"2026-08-03T17:59:00Z","available_time":"2026-08-03T18:00:00Z","proposal_id":"prop-42","on_chain_execution_id":"0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","off_chain_discussion_id":"forum-42","status":"executed","quorum_reached":true,"participation_bps":4200}]
        """.utf8
    )
}

private func presentationSubjectDevelopmentData() -> Data {
    Data(
        """
        [{"schema_version":"1.0.0","context":{"tenant_id":"11111111-1111-4111-8111-111111111111","workspace_id":"22222222-2222-4222-8222-222222222222","actor_id":"33333333-3333-4333-8333-333333333333","trace_id":"44444444-4444-4444-8444-444444444444"},"subject_id":"subject:55555555555545558555555555555555","source_subject_id":"repo:rsi/atlas","observation_id":"observation:dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd","observation_type":"github_release","source_family":"github","quality":"valid","provider_quality":"single_source","event_time":"2026-08-03T17:59:00Z","available_time":"2026-08-03T18:00:00Z","repository":"rsi/atlas","event_type":"release","cursor":"cursor-42","rate_limit_remaining":4999,"rate_limit_reset_at":"2026-08-03T19:00:00Z","ref":"v0.1.0","is_bot":false}]
        """.utf8
    )
}
