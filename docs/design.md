# Architecture

Runin serves a local, single-user dashboard from one container. The default Compose service can process a restored archive without Garmin credentials. The optional sync overlay mounts a read-only credential file.

1. [History discovery](../runin/history.py) queues Garmin activities and health data. The [archive](../runin/archive.py) stores versioned source objects in `raw.sqlite`.
2. [Processing](../runin/process.py) normalizes records into `runin.sqlite`. The [schema guide](database.md) describes relationships between workouts, samples, health readings and training totals.
3. The [API](../runin/app.py) serves local projections and static assets. The [dashboard](dashboard.md) reads workout details on demand.

## Data boundaries

Keep the server on loopback. It exposes personal data without a login. Back up the databases together using the [snapshot procedure](../README.md#backup-and-recovery).
