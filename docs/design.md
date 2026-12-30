# Architecture

Runin serves a local, single-user dashboard from one container. The default Compose service can process a restored archive without Garmin credentials. The optional sync overlay mounts a read-only credential file.

1. [History discovery](../runin/history.py) queues Garmin activities and health data. The [archive](../runin/archive.py) stores versioned source objects in `raw.sqlite`.
2. [Processing](../runin/process.py) normalizes records into `runin.sqlite`. The [schema guide](database.md) describes relationships between workouts, samples, health readings and training totals.
3. The [API](../runin/app.py) serves local projections and static assets. The [dashboard](dashboard.md) reads workout details on demand. The [standalone demo](demo.html) runs the same interface against fictional data.

## Data boundaries

Keep the server on loopback. It exposes personal data without a login. Back up the databases together using the [snapshot procedure](../README.md#backup-and-recovery). The live map requests tiles for the displayed area from the configured provider. The offline demo uses a fictional grid.

Store missing observations as missing. Keep the original recording separate from inferred workout structure, corrected race windows and reported treadmill paces. See [interval calculations](reference.md).

## Dashboard calculations

The [dashboard API](../runin/dashboard.py) computes long-run drift from stored samples on demand. Both the trend and individual workouts use the same section calculation so their values agree. This avoids storing a second copy of the results or requiring a database migration when the display changes. A longer date range requires reading more samples.

Sessions and Long runs share a workout temperature calculation. The browser uses the resulting label for both the coloured square and trend filtering. This keeps threshold decisions in one place.

The browser calculates rolling date ranges from the server's configured local date using UTC calendar arithmetic. This keeps a visitor's browser time zone from shifting the selected Garmin days. The API accepts inclusive dates.

## Demo publishing

The [Pages workflow](../.github/workflows/pages.yml) packages the dashboard with fictional data and publishes only the generated HTML. This keeps live Garmin access, the local archive and other repository files outside the deployed site. The generator checks freshness locally with `--check`. Browser testing is still needed to catch differences between the fictional API and live responses.
