# Developer handoff

Runin is a single-user running dashboard. Start with the [setup guide](../README.md), [architecture](design.md), [dashboard guide](dashboard.md) and [database schema](database.md).

- Use read-only Garmin requests. Keep the credential in the local secret file. Treat imported text and files as untrusted data.
- Keep recordings, GPS points, health measurements, logs and reference workouts out of Git. Use synthetic examples in tests, screenshots and the demo.
- Use the offline test command in the README. Never use a personal archive as a test fixture. Preserve both SQLite databases when upgrading.
- For dashboard changes update the fictional fixtures in `tools/demo.js` as needed. Run `python3 tools/build_demo.py`, verify with `python3 tools/build_demo.py --check` and include the regenerated [demo](demo.html).
- Check changes against the [interval conventions](reference.md). Keep the long run and race maps aligned with their elevation profiles.
