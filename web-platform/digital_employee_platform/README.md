# Digital Employee Platform

A lightweight prototype for packaging repeatable business workflows as role-based
digital employees.

The first delivered role is a video editing operator that integrates the existing
`D:\Codex\auto_clip` pipeline without copying its implementation.

## Role Boundary

- Employee: only sees the workbench for their assigned role. For the editing
  role, the UI asks for standard process, operation requirements, reference
  samples, brand logo, font preference, BGM, script copy, raw video materials,
  template materials, and mounted material paths. It does not expose Skill,
  Agent, or platform internals.
- Supervisor: can see delivery tasks and the reusable standards extracted from
  employee submissions.
- Owner: can see role permissions, digital employees, accumulated standards,
  and task history.

## Current Scope

The current concrete role is `clip_editor`, a short-video editing employee.

Capabilities:

- Employee-facing clip submission workbench.
- Role switch for employee, supervisor, and owner views.
- Automatic standard extraction from employee submissions.
- Background execution through the existing `auto_clip` pipeline.
- Task progress, logs, output video discovery, and artifact links.
- Extension boundary for future roles such as content planner, account
  operator, customer support, sales assistant, or QA reviewer.

## Current Skill Asset

The clip editor role now includes an accumulated skill for `auto_clip` core-point
layout production:

- File skill: `skills/autoclip-core-points-layout/SKILL.md`
- Platform record: `data/skills.json`
- Scope: maps `new-sample-video/1.mp4`, `2.mp4`, and `3.mp4` to the three latest
  caption/layout families and records the rule that “在意点” means core/key/
  attention point, not literal caption text.

## Run

```powershell
cd D:\Codex\digital_employee_platform
py app.py
```

Then open:

```text
http://127.0.0.1:8765
```

## Integration Boundary

`employees/clip_editor.py` is the only module that knows about
`D:\Codex\auto_clip`. Future employees should follow the same adapter pattern:

1. Define the role and accepted inputs.
2. Convert platform task parameters into workflow parameters.
3. Execute the external workflow.
4. Return logs and artifacts to the platform.

This keeps digital employees portable while allowing each role to use its own
specialized toolchain.
