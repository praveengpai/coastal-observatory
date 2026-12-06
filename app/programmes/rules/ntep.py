"""NTEP rule hooks. When the health system confirms TB, propose the patient's household members as contacts at
once (contact tracing), instead of waiting for the next scheduled screening run. Still only CANDIDATES: the ASHA /
health staff accept them after screening each contact."""


def on_transition(db, prog, enrolment, from_state, to_state):
    if to_state != "confirmed" or not enrolment.hh_id:
        return
    from ..screening import run
    from ...models import Person
    db.flush()
    members = {("person", pid) for (pid,) in db.query(Person.person_id).filter(Person.hh_id == enrolment.hh_id)
               if pid != enrolment.entity_id}
    if members:
        run(db, prog, only=members)
