"""A gated workflow for building software with Claude Code."""

import os

VERSION = "0.2.0"
SCHEMA_VERSION = 1  # of the files the workflow keeps for itself, such as the state
API_VERSION = 2  # of what other programs read: the status, the events, the requests, and the report
PACKAGE = os.path.dirname(os.path.realpath(__file__))
REPOSITORY = os.path.dirname(PACKAGE)
