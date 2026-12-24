"""A gated workflow for building software with Claude Code."""

import os

SCHEMA_VERSION = 1
PACKAGE = os.path.dirname(os.path.realpath(__file__))
REPOSITORY = os.path.dirname(PACKAGE)
