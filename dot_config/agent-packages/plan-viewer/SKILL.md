---
name: plan-viewer
description: Show a plan file with `leaf -w` in the `plan` tab of the current Herdr workspace. Hooks do this automatically when Claude submits a plan with ExitPlanMode; use it by hand for Codex or any other plan file.
---

In Claude plan mode, a hook opens the plan in the `plan` tab when ExitPlanMode is
called, and renames the file after approval from its first `# ` heading. Start
every plan with a short `# H1` title: it becomes the file name.

Codex has no such hook. Open a plan by hand:
`python3 ~/.config/agent-packages/plan-viewer/hooks/plan_view.py open /absolute/PLAN.md`

The tab is created in the caller's space (herdr-app) or workspace (herdr-tui) if
missing. Outside Herdr nothing happens. Orchestration workers are skipped; the
Chief shows the plan.
