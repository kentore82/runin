# Runin

Runin is a local running dashboard for Garmin Connect. Compare heart rate at the same pace across workouts, follow recovery between reps and see how a climb affected your race splits.

[Setup](#run-from-scratch) · [Backup and recovery](#backup-and-recovery) · [Settings](#optional-settings) · [Database guide](docs/database.md) · [MIT License](LICENSE)

**[Launch the interactive demo](https://kentore82.github.io/runin/)** · [Offline HTML](docs/demo.html)

To use the demo offline, choose **Download raw file** on GitHub and open the HTML file in your browser. All six tabs work offline with fictional workouts and illustrative maps. No Garmin account or Docker installation is required.

## Explore Runin

| Tab | What you can do |
| --- | --- |
| Training | Check today’s resting heart rate, HRV and sleep score. Compare annual totals and weekly time in zones. |
| Intervals | Compare up to eight workouts rep by rep. Explore pace, heart rate and lactate on a linked scatter plot. |
| Lactate | Explore linked rep readings over time and compare them with pace and heart rate. See the [Lactate guide](docs/dashboard.md#lactate). |
| Sessions | Overlay up to four full recordings. Align the first rep to compare efforts after different warm-ups. |
| Long runs | Compare heart rate drift at similar paces and temperatures. Explore each run on linked maps and charts. |
| Races | Find official personal bests, compare 5 km splits and review climbs and descents. |
| Health | Explore sleep, stress, resting heart rate and HRV over time. |

<details>
<summary>Preview two interval workouts with fictional data</summary>

![Runin comparing the heart rate and pace of two fictional six-rep treadmill workouts](docs/intervals-demo.png)

</details>

One Docker container serves the dashboard and imports Garmin data using read-only requests. Two SQLite files hold the archive and processed data. See the [architecture](docs/design.md) and [release notes](docs/progress.md).

Use **1M, 3M, 5M, 1Y** or **All time** across the six tabs. The [dashboard guide](docs/dashboard.md#date-ranges) explains calendar boundaries and which summaries always use the full history.

## Privacy

Runin stores personal health data, activity descriptions and GPS tracks locally. Keep the dashboard on localhost. It has no user authentication. Never commit credentials, database files, recordings or backups. Use fictional or redacted examples in public issues and screenshots.

Expanding a route with GPS data requests tiles from the configured map provider, revealing the approximate area. The [standalone demo](docs/demo.html) uses fictional routes and works offline.

## Run from scratch

### 1. Get the project

Use a Linux host with Git, curl, Docker Engine and the Docker Compose v2 plugin. Start Docker and make sure your user can run `docker info`. The first build downloads the Python image and dependencies. No host Python installation is required to run the app.

```sh
git clone https://github.com/kentore82/runin.git
cd runin
docker compose version
mkdir -p -m 700 data
export RUNIN_UID="$(id -u)" RUNIN_GID="$(id -g)"
```

Run the remaining commands from the repository root. Repeat the UID and GID export in each new terminal so the container can write to `data/` and read your optional key file. If port 8080 is busy, run `export RUNIN_PORT=8081` before starting and use that port in the browser.

**Already have a backup?** Follow [Restore and catch up](#restore-and-catch-up) now, before starting the container. Otherwise continue with step 2.

### 2. Start the dashboard without credentials

```sh
docker compose up --build -d --wait
curl -fsS "http://127.0.0.1:${RUNIN_PORT:-8080}/healthz"
```

Open [Training](http://localhost:8080/). A healthy response includes `"status":"ok"`. The first launch creates `data/raw.sqlite` for the archive and `data/runin.sqlite` for processed data. An empty dashboard is expected on a fresh clone. The service listens only on localhost and can run offline after the build.

### 3. Import Garmin history and enable scheduled sync

You need a Garmin Connect Personal API key for this step. On a fresh checkout, create the local credential file without overwriting an existing one.

```sh
test -e .env || install -m 600 .env.example .env
chmod 600 .env
```

Open `.env` in a local editor. Set `GARMIN_API_KEY` to your key and save it. The [optional settings](#optional-settings) can stay commented out. Keep the key out of shell commands, logs, chat and Git.

```sh
docker compose -f compose.yaml -f compose.sync.yaml up -d --build --wait
curl -fsS "http://127.0.0.1:${RUNIN_PORT:-8080}/api/sync"
docker compose logs --tail=50 -f runin
```

With an empty archive the sync overlay starts the first import automatically from 1 July 2024 by default. With a restored archive it resumes from the saved sync history. It can take time. Look for sync enabled, then `process.finish` and `sync.coverage`. Press Ctrl+C to stop following logs. The container keeps running. Reload the dashboard as data arrives. Use **Sync now** to retry a partial import. See [Automatic Garmin sync](#automatic-garmin-sync) for the schedule and retry behaviour.

### 4. Stop, restart or update

```sh
docker compose down
```

Both databases remain on the host. To update, run `git pull --ff-only` from the repository root and repeat the startup command from step 2 for offline use or step 3 for automatic sync. Always include the overlay when recreating a sync-enabled container. Startup applies migrations automatically. Back up both databases before an upgrade.

If startup fails, check `docker compose ps` and `docker compose logs --tail=50 runin`. For permission errors, check the directory owner and UID/GID exports. For empty charts, check the sync status and selected date range. Storage readiness and import completion are separate checks.

### Optional offline tests

With the service running, run the test suite in a separate container with temporary databases and no network access.

```sh
docker run --rm --network none "$(docker compose images -q runin)" python -m unittest discover -s tests -v
```

## Backup and recovery

Back up **`raw.sqlite` and `runin.sqlite` together**. The first contains the Garmin archive, sync history and download queue. The second contains the processed dashboard data. The app recreates its lock files. Keep the API key separately in a password manager.

### Create a verified snapshot

Run this from the repository root with Python 3 on the host. The command locks both writers, copies the databases and tests restoring each copy. If a sync or processing job holds a lock, let it finish and retry. Avoid copying live SQLite files directly.

```sh
mkdir -p -m 700 private/backups
python3 -m runin.backup "private/backups/$(date +%Y%m%d-%H%M%S)"
```

Check for both `raw.sqlite restore verified` and `runin.sqlite restore verified`. Keep a private copy of the timestamped folder on another device.

### Restore and catch up

1. Complete step 1 of [Run from scratch](#run-from-scratch) on the new machine. Use the same app version as the backup or a newer compatible version. The commands below assume the default `./data` directory. If this checkout has already run, stop it with `docker compose down`, stop any one-off imports and move the existing data directory aside before continuing.

2. Set `BACKUP` to the folder containing the two files from **one snapshot**. Run this block from the repository root. It refuses to overwrite a nonempty data directory. Keep the original backup untouched.

```sh
BACKUP="/path/to/your/snapshot"
(
  set -eu
  test -s "$BACKUP/raw.sqlite" && test -s "$BACKUP/runin.sqlite" || {
    echo "Both SQLite files are required. Check BACKUP." >&2
    exit 1
  }
  mkdir -p -m 700 data
  if [ -n "$(ls -A data)" ]; then
    echo "Preserve the existing data directory first." >&2
    exit 1
  fi
  install -m 600 "$BACKUP/raw.sqlite" "$BACKUP/runin.sqlite" data/
)
```

3. After both files copy successfully, start **offline**. Startup applies migrations to the working copies. Check that the dashboard shows the expected historical runs before enabling Garmin access.

```sh
export RUNIN_UID="$(id -u)" RUNIN_GID="$(id -g)"
docker compose up --build -d --wait
curl -fsS "http://127.0.0.1:${RUNIN_PORT:-8080}/healthz"
curl -fsS "http://127.0.0.1:${RUNIN_PORT:-8080}/api/coverage"
```

4. Follow [step 3](#3-import-garmin-history-and-enable-scheduled-sync) to configure a key for the **same Garmin account** and start the sync overlay. A missed schedule triggers catch-up on startup. If no sync is active, click **Sync now** to check immediately. No manual date range or forced reprocessing is needed.

5. Check [sync status](http://localhost:8080/api/sync) on the configured port. After a successful run, `enabled` is true, `active` is false, `pending` and `failed` are zero, `error` is null and `last` shows the recent completion time. Check the logs for `process.finish` with zero failures and incomplete groups. Refresh the dashboard to see new runs.

The app resumes unfinished downloads first, then scans through today from the last completed history date in the backup. It overlaps two days for runs and six for health, reusing archived FIT files. Without a completed history sync, discovery starts on 1 July 2024 by default. This catches up downtime but does not routinely rescan older history for late edits or gaps before the overlap.

## Optional settings

Keep the defaults or add overrides to the local `.env` alongside `GARMIN_API_KEY`. Existing installations need no changes. Copy individual lines from `.env.example` and remove the leading `#`. Keep the file private. Compose passes only the listed non-secret settings into the container environment. Scheduled sync still reads the key from the read-only file.

| Variable | Default | Effect |
| --- | --- | --- |
| `RUNIN_TIMEZONE` | `Europe/Oslo` | IANA time zone for today, the sync schedule and last import time. Garmin workout dates stay as recorded. |
| `RUNIN_HISTORY_START` | `2024-07-01` | Earliest date for discovery and dashboard date ranges. Use YYYY-MM-DD, today or earlier. |
| `RUNIN_SYNC_HOURS` | `07,11,18,22` | Comma-separated local hours from 0 to 23, each listed once. |
| `RUNIN_LONG_RUN_KM` | `18` | Non-interval runs must exceed this distance in km. Decimals are supported. |
| `RUNIN_MAP_TILE_URL` | `https://tile.openstreetmap.org/{z}/{x}/{y}.png` | Public HTTPS raster tile template for Long runs and Races. Include each placeholder once. |
| `RUNIN_GARMIN_TIMEOUT` | `30` | Positive socket timeout in seconds for Garmin requests. |

Repeat the startup command from step 2 or 3 after editing settings. Compose recreates the container when its environment changes. Invalid values stop startup and identify the setting. For Python commands outside Compose, export the desired non-secret variables in the shell.

Set the history start before the first sync. Moving it earlier on an existing archive does not trigger a historical backfill. Sync resumes from saved progress. Moving it later leaves stored records and all-time totals intact.

The map URL is visible to browsers. Use a trusted provider compatible with the displayed OpenStreetMap attribution. Credentials and query strings are unsupported. Expanding a GPS route requests tiles for that area from the provider. The route overlay is drawn locally. With the default provider, follow the [OpenStreetMap tile usage policy](https://operations.osmfoundation.org/policies/tiles/).

## Follow processing

```sh
docker compose logs --tail=50 -f runin
```

Base mode applies migrations and processes new or changed local archive groups without contacting Garmin. Look for `storage.ready`, then `process.committed` with row counts or `process.unchanged`. Check the final `failed` and `incomplete` counts. A healthy service indicates storage readiness, even if a resource failed. The last good rows survive a failed replacement.

After a manual archive import, run the first command below to process new inputs immediately. The second is optional and recalculates all supported groups from the local archive. Manual commands stream progress to their own terminal. Docker's service log contains the server's startup processing. Timestamps are UTC. No Garmin key is required to process data.

```sh
docker compose exec -T runin python -m runin.process
docker compose exec -T runin python -m runin.process --force
```

A failed or incomplete processing pass returns a nonzero exit code. Check the source archive or retry the import before repeating processing. Use only one sync or processing writer at a time. Keep both databases together when restoring backups.

## Archive one run and health day

With the service running, use a private, owner-only `.env` containing a `GARMIN_API_KEY=...` line. The importer reads it via standard input. The server needs no credentials for normal startup.

```sh
docker compose exec -T runin python -m runin.sync 2026-12-24 < .env
```

Use a date on or after the configured history start containing one treadmill run, or append `--activity-id ID` before the redirection to select a particular eligible outdoor or treadmill run. The date is Garmin local time. This command archives one activity summary, detail, original FIT ZIP, daily summary, sleep and HRV. It does not perform historical backfill or processing.

Rerun the same command to resume a partial import. After completion, repeating the command checks for changes and reuses the archived FIT. Failures report resource types and sanitized codes. Only one CLI import can run at a time. See [automatic Garmin sync](#automatic-garmin-sync) for recurring imports.

## Training and health

To refresh the current running zone definition and a range of weight readings, run the following with inclusive dates. This mode skips activity discovery. It uses Garmin running zones when present, otherwise the default set. Weight history is fetched in windows of up to 180 days and keyed by measurement time.

```sh
docker compose exec -T runin python -m runin.sync 2024-07-01 --metrics-until 2026-12-25 < .env
docker compose exec -T runin python -m runin.process
```

Watch for `metrics.ready` (stored versions and weigh-ins) and `zones.finish` (new calculations, assumptions and discrepancies for this pass). A zero calculated count is expected on repeat processing. For activities before the earliest available zone configuration, the processor marks the first observed definition as assumed.

The live UI uses `/api/coverage`, `/api/workouts`, `/api/workouts/{activity_id}`, `/api/races` and the training and health endpoints below. These read-only JSON endpoints return private data. Keep the service bound to localhost. Supply inclusive Garmin calendar dates as `start` and `end`.

- [Weekly training](http://127.0.0.1:8080/api/training?start=2026-10-19&end=2026-12-25) includes weekly time and distance, zone amounts and percentages, discrepancies, health averages and valid day counts.
- [Daily health](http://127.0.0.1:8080/api/health?start=2026-10-19&end=2026-12-25) includes resting HR, overnight HRV, sleep score, sleep seconds and stress.
- [Weight history](http://127.0.0.1:8080/api/weight?start=2024-07-01&end=2026-12-25) returns each recorded measurement in kg.

The partial flag describes date-range clipping. It does not imply complete Garmin coverage. Before backfill, only the individually imported days contribute to the totals.

## [Intervals](http://localhost:8080/#intervals)

The Intervals tab starts with no workouts selected. Select Treadmill or Outdoors and use the global date range. Browse ISO weeks by year with a fixed label for each month or type a title to search the entire selected period. Select up to eight recordings across weeks. Compare average HR and pace by consecutive lap number. Recognized reps use stored mean HR and reference cadence, excluding the first minute for reps of at least three minutes. Unparsed runs use whole-lap HR and cadence. Hover any graph to see average cadence, phase, lap distance and lap time. Click to pin or use the slider to step through laps.

The scatter plot pairs average HR with lap pace, faster to the right. Hover a dot to inspect the same rep across workouts. Optional dashed trends fit HR against speed within each workout’s observed pace range and require three distinct rounded paces spanning at least 5 s/km. Connect reps follows lap order, leaving gaps for missing pairs. Lactate labels show linked samples only. Rep numbers can be shown separately.

The Temperature column shows a coloured square and label based on the watch’s average lap reading. Treadmill and outdoor runs use separate ranges. Missing readings stay blank.

The rep table shows linked lactate in mmol/L. Missing or disputed readings stay blank. Workout details below the graphs show the selected descriptions, perceived effort out of 10 and a smiley with a feeling label. These stay visible as the cursor moves.

The finder includes every imported run, regardless of title, classification or sample availability. Recognized sessions show only work reps. Unparsed sessions omit marked rests and laps of at most 180 seconds lasting at most 60% as long and running at most 85% as fast as each adjacent lap. Other rests may remain. The cursor uses the same consecutive rep numbers as the graphs. Missing lap readings break the lines. Treadmill work reps use reported pace where available (marked with an asterisk), otherwise pace is lap timer time divided by lap distance, falling back to Garmin average lap speed. Each Y-axis automatically fits the selected lap values with a small margin. Missing readings are ignored and faster paces appear higher.

The list endpoint accepts inclusive start and end dates. The Intervals charts read `/api/workouts/{activity_id}/laps`. The legacy trace endpoint takes only the activity ID. It returns elapsed seconds, HR, pace in seconds/km, cadence, cumulative metres, signed rep number (negative for recovery), and a reported-pace flag. The Lactate tab uses the `/api/form` interval projection.

## Sessions comparison

Open [Sessions](http://localhost:8080/#sessions) and select up to four workouts using the same title or week finder as Intervals. Treadmill and outdoor selections stay separate. All four graphs include warm-up, recoveries, pauses and cooldown. **Workout start** uses elapsed time by default. Choose **First rep** to place each first work interval at 0:00, marked with a dashed line. Warm-up times become negative. This option requires an identified first rep in every selected workout, independent of reported pace. Changing alignment resets the cursor and keeps the full-workout totals unchanged. Hover to compare, click to pin, or move the slider. Sensor readings are shown at their recorded seconds. Missing values stay blank and gaps over five seconds break the line.

Pace uses 1,000 divided by positive watch speed in m/s. Dashed treadmill segments show reported work paces separately, marked with an asterisk at the cursor. When slow readings exceed 5:30/km the initial view clips them at the lower edge. The HR graph clips readings below 90 bpm and cadence defaults to 150–200 steps/min. **Show full range** restores each scale independently. HR and cadence are native samples and temperature is the watch reading.

**Workout details** below the charts shows date, title, description, average watch temperature, full active time in I1–I5 and Unknown, perceived effort and feeling. The temperature indicator applies the Intervals surface bands to the unrounded mean of all valid watch samples, including warm-up and cooldown. The table shows only the coloured square and band label, leaving missing readings blank. Zone totals come from Training and stay fixed when you move the cursor. Zero is displayed as 0:00 and missing totals as a dash. Recordings without samples still show details.

The read-only endpoint `/api/workouts/{activity_id}/session` returns sample arrays in the order elapsed seconds, HR (bpm), speed (m/s), cadence (steps/min) and temperature (°C). The field `first_rep_s` gives seconds from workout start to the first identified rep or null. Reported segments contain start, end and seconds/km. The session response includes zone durations in seconds, description and raw ratings. It excludes positions.

## Long runs

Open [Long runs](http://localhost:8080/#long-runs) to browse runs by month. Runs must exceed `RUNIN_LONG_RUN_KM` (18 km by default). The filter excludes interval and reference sessions, completed reps and common interval or recovery notation. Qualifying races can also appear here.

**Trends** excludes treadmill runs. Use it to compare heart rate drift and average heart rate at similar whole-run paces. Adjust the pace range and select one or more watch temperature categories. These controls filter the charts independently of the monthly list.

Expand a run to see its [temperature category](docs/reference.md#watch-temperature), kilometre splits and pace and heart rate charts. For GPS runs, zoom or drag the map and move over the route or elevation profile to inspect the same distance. Drift compares the middle and final thirds with the first third after a 2 km warm-up. See [how drift is calculated](docs/reference.md#heart-rate-drift) for an example and data quality requirements.

## Weekly history

Distance and time share ISO week numbers and seasonal bands. Both bars show the same weekly distance proportions at 60, 100, 120 and 140 km. Colour segments in the time chart are proportional guides, not measured times at each distance. Thursday determines the season of each week.

## Year by year

Training compares all imported calendar years using Garmin local run dates. The dates below each year are the first and last imported runs. Distance uses Garmin metres and running time uses timer seconds. Annual distance is rounded to whole kilometres and all annual times, including I1–I5, are rounded independently to whole hours. Scroll sideways on smaller screens. The weekly period and unit controls leave annual totals unchanged.

## Race timing

The four all-time PB cards show the fastest official times in the imported race history, regardless of date filters or the Official only toggle. Tied results use the earliest race. The cards show the race date, name and pace based on official distance.

Races uses recorded kilometre crossings and keeps official times separate. The processor checks paired FIT timer events for short recordings before or after a race. It trims at most 10 active seconds and 10 metres per edge, separated from the race by at least 10 stopped seconds. Boundary distances must be available and the retained distance must be within 4% of the event distance. Interior pauses still count toward elapsed time. The final split reflects the actual remaining recorded distance. Training and Sessions retain the complete recording.

Expand a race to see watch altitude in metres against recorded distance above the split table. Vertical lines mark each complete kilometre, with stronger lines every 5 km. Narrow screens hide some numbers while retaining the lines.

For 10K, half marathon and marathon races, the 5 km split column shows the preceding five kilometres at each complete 5 km marker. Times use unrounded recorded crossings. The Elevation column shows net metres per split (ascent minus descent). Whole Garmin lap totals are combined at kilometre boundaries, allowing up to 10 m for race-start corrections. Rounding can cause small differences from the activity total. When splits cut across laps, the table labels estimates based on an 11-sample centred mean of watch altitude within the race window. Positive and negative changes are distributed across split times and scaled separately to Garmin’s total ascent and descent. Missing values display a dash.

## Workout analysis

Processing includes workout classification, intervals, recovery, pace and lactate extraction, and race results and splits. In container logs `analysis.result` reports the structure classification and separate quality flags. Use only linked lactate observations and verified or sufficiently inferred comparable workouts. Never treat a missing value as zero.

See the [calculation reference](docs/reference.md) for interval boundaries, cadence, watch temperature and heart rate drift.

## Continue on another computer

Read [the project handoff](docs/handoff.md), [architecture](docs/design.md), [dashboard guide](docs/dashboard.md) and [calculation reference](docs/reference.md). Open the [standalone demo](docs/demo.html) locally in a browser. No server or credentials are needed.

For Garmin access, create a fresh local .env from .env.example with owner-only permissions and transfer the key via your password manager.

## Automatic Garmin sync

For this mode, keep the `.env` file owner-readable only. The Compose overlay mounts it read-only at `/run/secrets/garmin`. Use the same host UID as the file owner. The service reads the key for each sync. Do not share the file, databases or backup directory.

```sh
docker compose -f compose.yaml -f compose.sync.yaml up -d --build --wait
docker compose logs -f runin
```

This enables **Sync now** and the default 07:00, 11:00, 18:00 and 22:00 Europe/Oslo schedule. A missed slot triggers one catch-up when the container starts. The first sync discovers eligible runs from 1 July 2024 by default. Health includes rest days. Later passes overlap the previous scan by two calendar days for runs and six for health. They reuse existing FIT recordings, check zones daily and fetch weight in windows of up to 180 days. Garmin deletions do not remove local history. Run the base Compose command without the overlay to return to offline mode.

Read `/api/sync` for the latest completed archive timestamp, queue and error counts. In the service log, `history.progress` reports attempts, `process.finish` reports local processing and `sync.coverage` shows whole date ranges. An empty health response counts as a checked day and leaves the measurement blank. A failed request stays in the queue. **Sync now** resumes unfinished downloads. Check the dashboard after processing finishes. Reload an open tab to inspect a partial import during backfill.

## Maintaining the demo

The [Pages workflow](.github/workflows/pages.yml) rebuilds the demo when its sources change on `main`. It publishes only the generated HTML as `index.html`. You can also run it manually from GitHub Actions.

The generator combines the production HTML, CSS and JavaScript in `runin/web/` with a fictional local API in `tools/demo.js`. It reads no databases or credentials. Update the fixtures alongside API changes. Garmin sync is disabled and synthetic map tiles replace live street maps.

From the repository root, run `python3 tools/build_demo.py --watch` while editing the dashboard. Refresh the open HTML file after a rebuild. Stop the watcher with Ctrl+C. For a one-time rebuild, run `python3 tools/build_demo.py`. Run `python3 tools/build_demo.py --check` before committing and include the generated `docs/demo.html`. The check detects stale bundled files. Exercise changed features in a browser to verify their behaviour with the fixtures.
