# Project workflow

The user requests local Git commits at important steps. After a meaningful implementation, approved recovery, completed quota batch, or verified phase milestone, review the task-owned changes and make a descriptive local commit. Record a material interruption as an interruption, not as successful completion. Avoid commits for individual inference steps or routine polling.

Run checks appropriate to the change and record their actual result. For documentation/report-only milestones, use the relevant saved verification and consistency checks rather than rerunning unrelated experiments. Preserve all frozen scientific/execution sources and protocol records; Git operations must not reset budgets or regenerate historical reports.

Stage only relevant public source, tests, documentation and sanitized reports. Never include credentials, `.cache/`, `.env` files, local quota records, private `runs/` state, evaluator sidecars or response caches. Do not force-add ignored files. Retain those private files locally for checkpoint continuity.

New public test reports may redact local machine identifiers while preserving actual test outcomes and keeping raw originals privately. Do not rewrite historical artifacts whose hashes are frozen in an experiment protocol.

Commit stable milestone artifacts after their audit completes. If a live worker is still writing current reports, defer those changing reports until its batch checkpoint is stable. Push only when the user explicitly requests a push.
