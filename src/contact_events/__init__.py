"""
Contact events: ground-truth adapters, the candidate layer over the existing learned contact
detector, event-level evaluation, the rally adapter and the stroke-evaluation gate.

EXPERIMENTAL. Nothing in production imports this package (`tests/test_contact_stroke_increment.py`
checks import reachability from the dashboard and the analysis entry point). It changes no
existing contract: `validated_contact_event/1` (CONTACT_DOWNSTREAM_CONTRACT.md) stays the only
contract a downstream consumer may branch on, and nothing here can publish it.
"""
