"""Runs one part of the pipeline by itself, for the scenarios: build, or one round of a review."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from workflow.pipeline.build import build_tasks
from workflow.pipeline.lock import Locked, hold
from workflow.pipeline.review import run_round
from workflow.pipeline.stop import Stop
from workflow.reporting import requests

part, kind = sys.argv[1], sys.argv[2]
root = os.getcwd()
try:
    with hold(root):
        if part == "build":
            build_tasks(root)
        else:
            run_round(root, kind)
except Stop as stop:
    requests.open_request(root, stop.kind, str(stop))
    print(stop)
    sys.exit(1)
except Locked as error:
    print(error)
    sys.exit(1)
