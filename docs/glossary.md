# Glossary

One word for each thing, in the code, the skills, and the documents.

| Word | Meaning |
|---|---|
| **Milestone** | A version of the product: a goal, reached by several features, and released with a number |
| **Feature** | One thing someone will be able to do. One branch, one spec, one trip through the stages |
| **Spec** | What exactly will be built, agreed before the build. It lives as long as the feature is open |
| **Pick** | An answer you gave while planning. The spec holds them all, and they win over the feature document |
| **Decision** | A pick that someone could undo by mistake later. Recorded with its reason, for good |
| **Task** | One piece of the spec that works and can be tested on its own. One run builds it |
| **Acceptance criterion** | Something that can be observed when a task is done. It becomes one test |
| **Stage** | Where the work is, from Milestone to Feature Closed |
| **Gate** | A point only a person passes |
| **Pipeline** | The unattended work between two gates |
| **Run** | One agent process with an empty context and one job |
| **Review** | A check of the spec, the build, or the documentation by agents that did not make it. It has one or more rounds |
| **Reviewer** | A run that looks and reports findings |
| **Triage** | The run that decides which findings are right, and applies them |
| **Finding** | Something wrong, with evidence. `blocking` or `minor` |
| **Fix task** | A task a review added |
| **Request** | What the workflow waits for you to do |
| **Handoff note** | Why a task stopped, for you and for the next run |
| **Adapter** | The code that knows how one kind of project is tested and linted |
| **System** | A part of the product with its own rules and its own document |
| **Release check** | A search for faults that no single feature could show, before a milestone is released |
