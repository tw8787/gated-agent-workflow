# Status window

An optional program that displays the progress of the workflow in a terminal:

- the current phase, and the steps of the feature that are complete
- the task in progress, and the tasks that remain
- pauses for usage limits, and when work continues
- the most recent results
- any action required from the user

On Windows, it opens when unattended work starts, and remains open until it is closed. To disable it, set `status_window` to `false` in the [settings](../docs/configuration.md#settings). It can also be started by hand on any platform:

```
python status-window/status_window.py --root <project>
```

The program reads the workflow only through the [status API](../docs/status-api.md), so it can serve as a starting point for a dashboard or a notification service. The workflow does not depend on it, and this folder can be deleted.
