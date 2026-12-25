# Example: status window

A small program that displays the current stage, the progress, and any action required from the user. It reads the workflow only through the [status API](../../docs/status-api.md) and can be used as a starting point for a dashboard or a notification service.

On Windows, the workflow opens this window when unattended work starts. To disable it, set `notifications.window` to `false` in the [settings](../../docs/configuration.md#settings).

It can also be started by hand, on any platform, while work is in progress:

```
python examples/status-window/status_window.py --root <project>
```
