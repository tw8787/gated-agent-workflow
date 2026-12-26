# Design decisions

Most agent workflows depend on the model to follow its instructions and to report its own results accurately. This workflow assumes that it sometimes does neither. The following decisions result from that assumption.

## Rules are enforced in code, not in prompts

**Common approach:** each prompt or skill states when it may be used and what must happen first.

**This workflow:** one file, [`rules.json`](../workflow/rules.json), defines where each skill may run, which transitions exist, and what must hold on disk before each one. A hook rejects everything else before it happens.

**Reason:** a rule in a prompt holds only while the model follows it, and copies of a rule in several skills diverge.

**Cost:** the process is less flexible. Skipping a step requires explicit confirmation from the user.

## Agents do not commit their work

**Common approach:** the agent commits when it considers the task complete, and the result is reviewed afterwards.

**This workflow:** the agent proposes commits. The pipeline verifies the work and makes them. A task can change only the existing tests that it lists, and every other test is compared with its committed version.

**Reason:** the most damaging failure is an agent that passes a test by weakening it, because the result looks like a passing suite.

**Cost:** a task that needs to change an unlisted test is refused, even when the change is correct. When another run finds no way without the change, the task waits for the user.

## Checks compare with a recorded state

**Common approach:** the work is accepted when the tests pass and the linter reports nothing.

**This workflow:** the pipeline records what holds before an agent starts: which tests pass, what the spec and the tasks say, and what a review has seen. Afterwards it compares the work with that record. The files that decide how work is judged, such as linter settings, cannot be changed by the agent whose work is judged.

**Reason:** passing tests show little when the agent can also change the tests, their settings, or its own task. The pipeline's own tests therefore simulate agents that do so: they [weaken tests, switch them off from another file, and rewrite the plan](../tests/test_runs.py), and each attempt must be refused.

**Cost:** legitimate changes to tests must be planned. The comparison protects only what the tests cover, so finding missing tests remains the work of the reviews and the release check.

## Authors do not review their work

**Common approach:** the same session is asked to check what it produced, or every finding of a reviewer is applied.

**This workflow:** reviewers start with an empty context and a checklist, and must support each finding with evidence. A separate triage verifies the findings and rejects those that are wrong. Reporting no findings is a valid result.

**Reason:** a model tends to defend its own reasoning. A model asked to find problems reports some whether or not they exist, so applying every finding never converges.

**Cost:** reviewing takes nearly as many agent runs as building.

## Review effort follows risk

**Common approach:** every change is reviewed to the same depth.

**This workflow:** the first round covers everything, and later rounds cover only what changed. A missing test is serious only when a fault would cost the user data, give a wrong result, or prevent the user from continuing.

**Reason:** in one measured feature, reviewers read 51 documents, and the 27 that had not changed produced no findings. Treating every missing test as serious led to 19 additional tasks, and none of the new tests detected a fault.

**Cost:** an error in an unrelated document remains until a feature changes it or the release check reads it. The measurement covers one feature.

## Specs are temporary

**Common approach:** specs are kept in the repository as a permanent description of the product.

**This workflow:** the spec is deleted when the feature closes. The tests, the documentation, and a short list of decisions remain. A decision is recorded only when a reader of the code and the documentation would otherwise reverse it by mistake.

**Reason:** a spec describes an intention. After the build it becomes a second, outdated description, and an agent that finds it will rely on it.

**Cost:** the full reasoning behind a feature is not preserved.

## The workflow is linked into projects

**Common approach:** prompts and scripts are copied into each repository, or installed as a plugin.

**This workflow:** a project contains links to one checkout of this repository. An improvement applies to every project and branch immediately.

**Reason:** when the workflow was part of a project, every improvement had to be merged into each open branch. Plugins rename their skills, which the state rules cannot cover.

**Cost:** a project's history does not record the version of the workflow. Git does not see changes made through a link, so the pipeline compares fingerprints of the workflow files before and after each run.
