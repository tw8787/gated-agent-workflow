"""Runs one piece of work with an AI agent, in a fresh context, and says how it ended.

runner.py holds what is true for any agent: retries, usage limits, the budget,
and the log. claude.py is the only module that knows how Claude Code is
started. Another agent needs one module with the same start() and
orphaned_runs().
"""
