"""
Four-player (doubles) stroke ANNOTATION app: a standalone, human-in-the-loop tool.

It shows footage the project's rights gate permits, with the existing AI outputs as read-only
overlays and suggestions, and records human-reviewed stroke events. It never loads, runs or
trains a model, never turns an AI output into a verified label, and never marks a record
training-ready while rights, taxonomy or review conditions are unresolved.

Nothing outside this folder imports it. See README.md.
"""
APP_VERSION = "four_player_annotation_app/1"
