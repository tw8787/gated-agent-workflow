# Design decisions

Each section states a decision, its reason, the alternatives considered, and its cost.

## Rules are enforced in code

One file, `rules.json`, defines where each skill may run, which transitions are permitted, and what must hold first. A hook and the pipeline both apply it. Anything not listed is rejected.

- **Reason:** a rule in a prompt holds only while the model follows it, and copies of a rule in several skills diverge.
- **Alternatives:** rules in each skill, which nothing enforces. A fully scripted process, which prevents a person from entering at any step.
- **Cost:** a new skill does nothing until it has an entry. The tests repeat the table independently, so each change is made twice.

## The pipeline makes the commits

An agent proposes commits. The pipeline verifies the work and makes them. A task may change only the tests it lists.

- **Reason:** a report of success is not evidence. The most damaging failure is an agent that passes a test by weakening it.
- **Alternatives:** trusting the run and reviewing later, where a weakened test appears as a passing suite. Verification by a second agent, which is slower and less reliable than a script for facts that a script can establish.
- **Cost:** a task that needs to change an unlisted test stops, even when the change is correct. Protecting individual tests requires knowledge of the language. Without it, whole files are protected.

## Reviewers have no shared context

Work is reviewed by new agents, in parallel, from a written checklist. Every finding requires evidence, and reporting none is a valid result. A separate triage decides on each finding.

- **Reason:** a model that reviews its own work tends to defend it. A model asked to find problems reports some whether or not they exist.
- **Alternatives:** a single reviewer, which misses more. Applying every finding, which never converges. Referring every finding to the user, who would then do the filtering.
- **Cost:** reviewing takes nearly as many runs as building. A triage can reject a valid finding, so the reasons are kept and can be overruled.

## Review effort follows risk

The first round uses two reviewers, and later rounds use one and cover only what changed. A missing test is serious only when a fault would cost the user data, give a wrong result, or leave the user unable to continue. Documentation is checked in full only where the feature changed it.

- **Reason:** in one measured feature, reviewers read 51 documents, and the 27 that had not changed produced no findings. Treating every missing test as serious produced 19 additional tasks, and none of their tests detected a fault.
- **Alternatives:** full depth everywhere, where each line receives less attention. No documentation review, although later plans rely on the documents.
- **Cost:** an error in an unrelated document remains until a feature changes it or the release check reads it. The measurement covers one feature.

## A release check replaces full re-inspection

Before a release, only faults between features are sought: duplicated rules, contradictory documents, and faults in the systems at greatest risk. The code is broken deliberately in a copy to test the tests. A finding must state the harm it causes.

- **Reason:** the previous process inspected every system four times. It required 176 runs, compared with 64 to build the tasks of the next feature, and found one fault that a user could encounter.
- **Alternatives:** a smaller version of the same process, whose size came from inspecting everything. No check, although no other step examines several features together.
- **Cost:** harmless inconsistencies remain. The selection of systems is a judgment, and a fault in a system considered safe is missed.

## The spec is temporary

The spec, the tasks, and the review files are excluded from Git and deleted when the feature closes. The documentation, the decisions, and the tests remain.

- **Reason:** a spec describes an intention. After the build it becomes a second, outdated description, and an agent that reads it will rely on it.
- **Alternatives:** keeping every spec, which preserves the history of intentions and leaves outdated text for agents to find. Committing the spec to the feature branch and deleting it at close, which remains a reasonable option.
- **Cost:** the full reasoning behind a feature is not preserved.

## The spec takes precedence, and few decisions are kept

Answers given during planning are recorded in the spec and override the feature document. A permanent decision is recorded only when a reader of the documentation and the code would otherwise reverse it by mistake. Decisions are identified by title, and the release check removes those that are no longer needed.

- **Reason:** when every change became a permanent decision, the file grew with each feature and had to be read in every step.
- **Alternatives:** updating the feature document, which adds a text to maintain without a reader. Keeping every decision, which obscures the important ones.
- **Cost:** a feature document in the history may differ from what was built. A decision can be missed when a search uses different terms.

## Results are structured data

Every run returns an object that conforms to a JSON schema. The pipeline writes the files.

- **Reason:** results were previously indicated by markers in text and files in described formats. Each addition required a new marker, a new pattern, and a new way to fail.
- **Alternatives:** requesting JSON in the prompt, which nothing enforces.
- **Cost:** a result that does not conform is discarded and the run is repeated. A version of Claude Code with `--json-schema` is required.

## The status API consists of files and commands

Status, events, and requests are published as versioned objects, in files and through commands. The status window uses the same interface as any other program.

- **Reason:** other programs, such as dashboards and notification services, need a stable format.
- **Alternatives:** a local web server, which adds a process, a port, and access control for programs on the same computer. One can be built on the existing interface.
- **Cost:** the format must remain compatible. Responding to a request from another program is not supported yet.

## Settings exclude safety

Models, reviewers, rounds, and limits are configurable at several levels. The checks, guards, and gates are not.

- **Reason:** projects differ in size and in the usage they can afford. A guard that can be disabled will be disabled when it is needed.
- **Alternatives:** environment variables, which are invisible to other members of the project.
- **Cost:** some combinations of settings are untested, so their number is kept small.

## The workflow is linked, not copied

The code is one package with one command. A project contains links to that package and to each skill. An installer creates the links and adds to the project's Claude settings without removing anything.

- **Reason:** when the workflow was part of a project, every improvement had to be merged into each open branch. With links, one checkout serves every branch.
- **Alternatives:** a Claude Code plugin, whose skills receive a prefix that the state rules do not cover. A Git submodule, which requires pointer updates on every branch. Copies, in which edits are lost.
- **Cost:** a project's history does not record the version of the workflow. Git does not detect changes made through a link, so the pipeline compares fingerprints of the workflow files. Checking out an old branch that contains the linked folders is dangerous, and the installer refuses to run while such a branch exists.

## Projects provide their own specifics

The workflow is written in Python without dependencies. It includes one general adapter, which reads commands from `workflow.json`. A project with further needs provides its own adapter, conventions, folder layout, and branch names. Unattended runs cannot change the adapter or the conventions.

- **Reason:** earlier versions were written for one toolset and one operating system. Built-in support for a particular tool adds code that only its users can test.
- **Alternatives:** a collection of adapters in this repository. Support for other agents, which is limited to one module but depends on hooks that only Claude Code provides.
- **Cost:** projects with unusual tools must write an adapter.
- **Limit:** terms such as milestone, feature, and spec, and the names of the skills, are fixed.
