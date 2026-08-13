-- Extend immutable subject observation authority to governance and development records.

ALTER TABLE atlas_domain.subject_observation_bindings
DROP CONSTRAINT subject_observation_bindings_authority_check;

ALTER TABLE atlas_domain.subject_observation_bindings
ADD CONSTRAINT subject_observation_bindings_authority_check
CHECK (authority IN ('market', 'chain', 'governance', 'development'));

ALTER TABLE atlas_domain.subject_observation_bindings
DROP CONSTRAINT subject_observation_bindings_check;

ALTER TABLE atlas_domain.subject_observation_bindings
ADD CONSTRAINT subject_observation_bindings_check
CHECK (
    (authority = 'market' AND observation_type = 'market_tick')
    OR
    (
        authority = 'chain'
        AND observation_type IN ('bitcoin_block', 'evm_block', 'solana_slot')
    )
    OR (authority = 'governance' AND observation_type = 'governance_proposal')
    OR (authority = 'development' AND observation_type = 'github_release')
);
