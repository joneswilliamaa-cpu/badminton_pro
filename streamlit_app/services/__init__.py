"""
Service package. Importing any service settles the process's access mode first
(streamlit_app/security/boundary.py): outside development mode the ownership guard is attached
before a storage function can run, whatever entry point started the process.
"""
from streamlit_app.security import boundary as _boundary

_boundary.activate()
