"""Asset governance: provenance registry, quarantine, model-data dependencies and packaging checks.

Standard library only, so the checks run in CI without the ML stack. Nothing here decodes a
video or an image: files are identified by SHA-256 and by their leading bytes.
"""
