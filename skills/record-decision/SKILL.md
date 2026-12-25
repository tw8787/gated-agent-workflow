---
name: record-decision
model: sonnet
description: "Writes one decision into docs/decisions.md, or replaces one that changed. Use when plan-feature or user-review dispatches it after the user has decided. Not for how the product works, for rules of the workflow, or for a release."
user-invocable: false
---

# record-decision

Record one decision the user has made. It is in the context: what was decided, why, and what was rejected.

`docs/decisions.md` holds only what someone who reads the documentation and the code, and nothing else, would undo by mistake. If this one does not pass that test, say so and stop: it belongs in the spec, and then in the documentation. A rule of the workflow or a release is never a decision here.

1. Read the index, and search the file for the subject. If an entry already says this, stop and report it.
2. Append the entry, with the Edit tool. Ten lines or fewer, blank ones not counted:

   ```markdown
   ## <The decision in one plain sentence of 12 words or fewer>

   **Date:** YYYY-MM-DD

   **Decision.** <What was decided, in one to three sentences that need nothing else to be understood.>

   **Why.** <Why this, and what was given up for it, in one to three sentences.>

   **Rejected.** <Only what someone could plausibly propose again, or slip into without noticing. Leave it out when there is nothing.>

   - **<The option>:** <why it lost, in one sentence.>
   ```

   A decision is known by its title, so no two are the same, and there are no numbers. Say what was decided, not what was not, in the present tense and in the words the documentation uses. Name systems and ideas, not files, tasks, or vendors. Link only to other entries, to a feature document, or to a milestone. When a source matters, say what kind it is, not its name.
3. Add a row to the index: the linked title, and the date.
4. If it replaces an entry, delete that entry and its row. Search `docs/documentation/`, `docs/system-map.md`, and the file itself for links to the old title (`#` and the title in lower case, with hyphens for spaces and no punctuation), and point them at the new one.
5. If the user withdrew a decision and nothing replaces it, delete its entry and its row, and remove or repoint every link to it.

Never leave a link that leads nowhere. If one is in a file you may not change, say so. If the reason is missing, ask the skill that dispatched you: a decision without its why is not worth recording.

A decision that changed is a new entry, never an edit of the old one. Only a typo, a broken link, or an old name is edited in place.

Report the title, the entry it replaced, and every file you changed. The skill that dispatched you commits them.
