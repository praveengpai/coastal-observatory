"""Wave 1 One Health core (docs/WAVE1_ONE_HEALTH.md).

Shared by every Wave 1 module so they join up instead of each inventing its own places and signals:

  config.py       partner placeholders (vet partner, NIO sites and test list, pilot sites) read from partners.json
  catalogue.py    the 46 master-plan modules with pillar, wave and status badge (roadmap, navigation)
  core_tables.py  X2 data model extension: places (oh_site), facilities (oh_facility), animal holdings
                  (animal_holding), animal events (animal_event), and the shared signal inbox (oh_signal)
  common.py       role groups, small-cell suppression, raise_signal() used by every module to feed the Event Desk

Module tables live in app/onehealth/<module>_tables.py and are imported by their app/ext_oh_<module>.py, so
init_db creates them (ext_* modules are imported automatically).
"""
