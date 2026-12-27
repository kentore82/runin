# runin

A local dashboard for training volume, interval and session comparisons, race results and health trends. One Docker container serves the dashboard and processes read-only Garmin Connect imports into two local SQLite databases.

[MIT License](LICENSE) · [Version 1.0.0](docs/progress.md) · [Derived database guide](docs/database.md) · [Backup and recovery](#backup-and-recovery)

## Privacy

Runin stores personal health data, activity descriptions and GPS tracks locally. Keep the dashboard on localhost. It has no user authentication. Never commit credentials, database files, recordings or backups. Use fictional or redacted examples in public issues and screenshots.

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

### 2. Start the dashboard without credentials

```sh
docker compose up --build -d --wait
curl -fsS "http://127.0.0.1:${RUNIN_PORT:-8080}/healthz"
```

Open [Training](http://localhost:8080/). A healthy response includes `"status":"ok"`. The first launch creates `data/raw.sqlite` for the archive and `data/runin.sqlite` for processed data. An empty dashboard is expected on a fresh clone. The service listens only on localhost and can run offline after the build.

If you have a verified backup, follow [Backup and recovery](#backup-and-recovery) to restore both databases together. Otherwise continue with the Garmin import.

### 3. Import Garmin history and enable scheduled sync

You need a Garmin Connect Personal API key for this step. On a fresh checkout, create the local credential file without overwriting an existing one.

```sh
test -e .env || install -m 600 .env.example .env
chmod 600 .env
```

Open `.env` in a local editor. Set the single `GARMIN_API_KEY` entry to your key and save it. Keep the key out of shell commands, logs, chat and Git.

```sh
docker compose -f compose.yaml -f compose.sync.yaml up -d --build --wait
curl -fsS "http://127.0.0.1:${RUNIN_PORT:-8080}/api/sync"
docker compose logs --tail=50 -f runin
```

The sync overlay starts the first import automatically from 1 July 2024. It can take time. Look for sync enabled, then `process.finish` and `sync.coverage`. Press Ctrl+C to stop following logs. The container keeps running. Reload the dashboard as data arrives. Use **Sync now** to retry a partial import. See [Automatic Garmin sync](#automatic-garmin-sync) for the schedule and retry behaviour.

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

With the service running, use a private, owner-only `.env` containing the single `GARMIN_API_KEY=...` line. The importer reads it via standard input. The server needs no credentials for normal startup.

```sh
docker compose exec -T runin python -m runin.sync 2026-12-24 < .env
```

Use a date from July 2024 onwards containing one treadmill run, or append `--activity-id ID` before the redirection to select a particular eligible outdoor or treadmill run. The date is Garmin local time. This command archives one activity summary, detail, original FIT ZIP, daily summary, sleep and HRV. It does not perform historical backfill or processing.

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

The list endpoint accepts inclusive start and end dates. The Intervals charts read `/api/workouts/{activity_id}/laps`. The legacy trace endpoint takes only the activity ID. It returns elapsed seconds, HR, pace in seconds/km, cadence, cumulative metres, signed rep number (negative for recovery), and a reported-pace flag. The previous `/api/form` interval projection remains available for compatibility.

## Sessions comparison

Open [Sessions](http://localhost:8080/#sessions) and select up to four workouts using the same title or week finder as Intervals. Treadmill and outdoor selections stay separate. All four graphs include warm-up, recoveries, pauses and cooldown. **Workout start** uses elapsed time by default. Choose **First rep** to place each first work interval at 0:00, marked with a dashed line. Warm-up times become negative. This option requires an identified first rep in every selected workout, independent of reported pace. Changing alignment resets the cursor and keeps the full-workout totals unchanged. Hover to compare, click to pin, or move the slider. Sensor readings are shown at their recorded seconds. Missing values stay blank and gaps over five seconds break the line.

Pace uses 1,000 divided by positive watch speed in m/s. Dashed treadmill segments show reported work paces separately, marked with an asterisk at the cursor. When slow readings exceed 5:30/km the initial view clips them at the lower edge. The HR graph clips readings below 90 bpm and cadence defaults to 150–200 steps/min. **Show full range** restores each scale independently. HR and cadence are native samples and temperature is the watch reading.

**Workout details** below the charts shows date, title, description, average watch temperature, full active time in I1–I5 and Unknown, perceived effort and feeling. The temperature indicator applies the Intervals surface bands to the unrounded mean of all valid watch samples, including warm-up and cooldown. The table shows only the coloured square and band label, leaving missing readings blank. Zone totals come from Training and stay fixed when you move the cursor. Zero is displayed as 0:00 and missing totals as a dash. Recordings without samples still show details.

The read-only endpoint `/api/workouts/{activity_id}/session` returns sample arrays in the order elapsed seconds, HR (bpm), speed (m/s), cadence (steps/min) and temperature (°C). The field `first_rep_s` gives seconds from workout start to the first identified rep or null. Reported segments contain start, end and seconds/km. The session response includes zone durations in seconds, description and raw ratings. It excludes positions.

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

For interval calculations see [FIT validation](docs/reference.md#fit-validation) for boundary and cadence conventions.

## Continue on another computer

Read [the project handoff](docs/handoff.md), [v1 technical design](docs/design.md), [dashboard decisions](docs/dashboard.md) and [reference protocol](docs/reference.md).

For Garmin access, create a fresh local .env from .env.example with owner-only permissions and transfer the key via your password manager.

## Automatic Garmin sync

For this mode, keep the single-line `.env` file owner-readable only. The Compose overlay mounts it read-only at `/run/secrets/garmin`. Use the same host UID as the file owner. The service reads the key for each sync. Do not share the file, databases or backup directory.

```sh
docker compose -f compose.yaml -f compose.sync.yaml up -d --build --wait
docker compose logs -f runin
```

This enables **Sync now** and the 07:00, 11:00, 18:00 and 22:00 Europe/Oslo schedule. A missed slot triggers one catch-up when the container starts. The first sync discovers eligible runs from 1 July 2024. Health includes rest days. Later passes overlap the previous scan by two calendar days for runs and six for health. They reuse existing FIT recordings, check zones daily and fetch weight in windows of up to 180 days. Garmin deletions do not remove local history. Run the base Compose command without the overlay to return to offline mode.

Read `/api/sync` for the latest completed archive timestamp, queue and error counts. In the service log, `history.progress` reports attempts, `process.finish` reports local processing and `sync.coverage` shows whole date ranges. An empty health response counts as a checked day and leaves the measurement blank. A failed request stays in the queue. **Sync now** resumes unfinished downloads. Check the dashboard after processing finishes. Reload an open tab to inspect a partial import during backfill.

## Backup and recovery

From the repository root, use a new destination for each snapshot. The backup command runs on the host, takes both writer locks, copies both databases and checks a test restore in a temporary directory. Allow space for both copies.

```sh
python3 -m runin.backup "data/backup-$(date +%Y%m%d-%H%M%S)"
```

To restore, stop the service and any one-off imports. Preserve the current data directory. Copy both verified SQLite files from the same snapshot into a new private directory, retaining ownership and mode 600. Start the base service with `RUNIN_DATA_DIR` set to that directory. Check readiness, coverage and the dashboard before enabling the sync overlay with the same directory. Keep a separate private backup on another device for disk failure.
