# 10. A status API of files and commands

Status: accepted, 2026-12-24

## Context

The status window read a file that several scripts wrote, each with its own words: a finished run could be `stopped`, `finished`, or `waiting for the user`. Nobody else could build on that, and there are many things to build: a dashboard, a message on a phone, a companion on the desktop that speaks.

## Decision

The workflow describes its own work in three objects with versioned schemas: a **status** (now), **events** (what happened, only ever added to), and a **request** (what the user must do). They are files and commands. The status window is their first reader and gets nothing special.

A request names what is asked, the choices, and the command that answers it. Answering from another program is reserved in the format and not built. When it is, an unattended agent will not be able to use it.

## Alternatives

- **A local web server.** Easier for a web page. It adds a process to keep alive, a port, and the question of who may connect, for programs that run on the same computer anyway. One can be built on top.
- **Build answering now.** There is no second front end yet, and an unused interface is usually wrong.

## Consequences

- Anything that can read a line of JSON can follow the work.
- The format is a promise. A field cannot be renamed without a new version.
- Another computer needs something in between.
