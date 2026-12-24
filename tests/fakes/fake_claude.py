"""A stand-in for the `claude` CLI: plays scripted answers, so the pipeline runs offline.

Reads the prompt on stdin, takes the first unused answer in FAKE_CLAUDE_PLAN
whose "match" pattern is in the prompt, does its actions in the working directory, and
prints the stream-json events the runner reads. Parallel runs claim answers
atomically. A prompt nothing matches is an error, so a test never passes by
accident.
"""

import json
import os
import re
import subprocess
import sys


def claim(plan_path: str, prompt: str) -> dict:
    with open(plan_path, encoding="utf-8") as handle:
        answers = json.load(handle)
    for index, answer in enumerate(answers):
        if not re.search(answer["match"], prompt):
            continue
        try:
            os.mkdir(f"{plan_path}.used-{index}")
        except FileExistsError:
            continue
        return answer
    print("fake claude: no unused answer matches the prompt", file=sys.stderr)
    sys.exit(9)


def act(action: dict) -> None:
    if "write" in action:
        folder = os.path.dirname(action["write"])
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(action["write"], "w", encoding="utf-8", newline="\n") as handle:
            handle.write(action["text"])
    elif "delete" in action:
        os.remove(action["delete"])
    elif "git" in action:
        subprocess.run(["git", *action["git"]], check=True, capture_output=True)


def main() -> None:
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    prompt = sys.stdin.read()
    if os.environ.get("CLAUDE_UNATTENDED") != "1":
        print("fake claude: the run is not marked unattended", file=sys.stderr)
        sys.exit(8)
    if "--json-schema" not in sys.argv or not json.loads(sys.argv[sys.argv.index("--json-schema") + 1]):
        print("fake claude: the run asks for no schema", file=sys.stderr)
        sys.exit(7)
    answer = claim(os.environ["FAKE_CLAUDE_PLAN"], prompt)
    with open(os.environ["FAKE_CLAUDE_PLAN"] + ".prompts", "a", encoding="utf-8") as handle:
        handle.write(json.dumps(prompt) + "\n")
    for action in answer.get("do", []):
        act(action)
    step = {"type": "tool_use", "name": "Bash", "input": {"command": "git status"}}
    print(json.dumps({"type": "assistant", "message": {"content": [step]}}))
    if "raw" in answer:
        print(answer["raw"])
        return
    print(
        json.dumps(
            {
                "type": "result",
                "result": json.dumps(answer.get("result", "")),
                "structured_output": answer.get("result"),
                "num_turns": 3,
                "usage": {"input_tokens": 90, "output_tokens": 10},
                "terminal_reason": answer.get("terminal_reason", "completed"),
            }
        )
    )


if __name__ == "__main__":
    main()
