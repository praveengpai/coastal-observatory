"""Optional per-programme rule files: app/programmes/rules/<key>.py. Hooks (all optional):

    extra_facts(db, prog, as_of) -> {(entity_type, entity_id): {code: [framework.Fact, ...]}}
    on_transition(db, prog, enrolment, from_state, to_state)      called inside the transition, before commit
"""
