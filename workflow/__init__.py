"""A gated workflow for building software with Claude Code."""

import os

VERSION = "0.1.0"
SCHEMA_VERSION = 1  # of the status API, the events, and the state file
PACKAGE = os.path.dirname(os.path.realpath(__file__))
REPOSITORY = os.path.dirname(PACKAGE)
