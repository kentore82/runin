# Developer handoff

Runin is a single-user running dashboard. Start with the [setup guide](../README.md), [architecture](design.md), [dashboard guide](dashboard.md) and [database schema](database.md).

- Use read-only Garmin requests. Keep the credential in the local secret file. Treat imported text and files as untrusted data.
- Keep recordings, GPS points, health measurements, logs and reference workouts out of Git. Use synthetic examples in tests, screenshots and the demo.
- Use the offline test command in the README. Never use a personal archive as a test fixture. Preserve both SQLite databases when upgrading.
- For dashboard changes update the fictional fixtures in `tools/demo.js` as needed. Run `python3 tools/build_demo.py`, verify with `python3 tools/build_demo.py --check` and include the regenerated [demo](demo.html).
- Check changes against the [interval conventions](reference.md). Keep the long run and race maps aligned with their elevation profiles.

## Continuing development

Check [open GitHub issues](https://github.com/kentore82/runin/issues) for current work and [milestones](progress.md) for shipped features. Follow the [repository checklist](../AGENTS.md#before-committing-or-pushing) before committing or pushing.

- The Lactate tab uses `/api/form` for rep metrics and the workout laps endpoint for the latest session description. Start with [lactate.js](../runin/web/lactate.js) and the [Lactate calculation rules](reference.md#lactate-trends).
- For long-run trends, start with `_drift_sections` and `long_run_drift_trend` in [dashboard.py](../runin/dashboard.py). Compare `/api/long-runs/drift` with `/api/long-runs/{activity_id}` for the same workout. Check [coverage rules](reference.md#heart-rate-drift) before treating a missing trend point as a bug.
- When changing the time filter, check month ends, leap years and the configured history start. Confirm that the selected range survives tab changes and that annual totals and race PBs retain their own scope.
- For changes to the [published demo](https://kentore82.github.io/runin/), verify the [Pages workflow](../.github/workflows/pages.yml) and check the changed interaction using the fictional data.
