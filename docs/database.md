# Derived database guide

This guide lists the tables and field types in `runin.sqlite`. Missing values are stored as SQL NULL. An absent child row differs from a row with missing fields.

## How to use the data

Start at activities for runs or daily_health for calendar days. Join by local date for daily context. Aggregate each one-to-many branch before combining laps, records and zone totals to avoid multiplying distances or counts. Composite references below use the columns together. Archive references are logical links outside this database.

- **Sessions** uses native sensor records when available. The [legacy trace](../runin/dashboard.py) trims recognized runs to the work block, resets time, rounds pace and omits temperature. The session endpoint returns the full stream and keeps device speed separate from reported treadmill pace.
- **Intervals** uses mean_hr and mean_cadence_spm from the same work window. Unparsed runs retain whole-lap means.
- **Long runs** reads `distance_m`, `elapsed_s`, `hr_bpm` and `temperature_c` from [activity_samples](#activity_samples) in sequence order. The API calculates [drift and temperature](reference.md#heart-rate-drift) on request. The pace filter uses `activities.timer_s` and `activities.distance_m`.
- **Training** shows zone aggregates. Sessions reads the same full-workout totals for Workout details. Both APIs retain Unknown, while the dashboard displays only I1–I5.
- **Available beyond the charts** are record-level power, ground contact, vertical motion, step length, balance, position, altitude and respiration, timer events and individual HRV readings. Keep private coordinates, free text and JSON out of public outputs.

## Units and conventions

UTC timestamps use ISO text. Dates refer to Garmin calendar days. HR and zone floors use beats/min, cadence steps/min, respiration breaths/min. Suffixes s, ms, m, mm, mps, s_km, w, kg, kcal, pct, deg and c mean seconds, milliseconds, metres, millimetres, metres/second, seconds/km, watts, kilograms, kilocalories, percent, degrees and °C respectively. Watch temperature is a device reading. Counts and ordinal numbers are unitless. Flags use 0/1 or processor text codes.

## Table index

- [alembic_version](#alembic_version)
- [processing_runs](#processing_runs)
- [processing_inputs](#processing_inputs)
- [activities](#activities)
- [activity_laps](#activity_laps)
- [activity_samples](#activity_samples)
- [timer_events](#timer_events)
- [daily_health](#daily_health)
- [sleep](#sleep)
- [hrv_samples](#hrv_samples)
- [workout_families](#workout_families)
- [workouts](#workouts)
- [workout_intervals](#workout_intervals)
- [lactate_measurements](#lactate_measurements)
- [races](#races)
- [race_splits](#race_splits)
- [zone_definitions](#zone_definitions)
- [zone_coverage](#zone_coverage)
- [activity_zones](#activity_zones)
- [weight_measurements](#weight_measurements)

## alembic_version

Primary key `version_num`

One installed migration head. Alembic writes the revision identifier when applying [schema migrations](../runin/migrations/runin/versions). This tracks schema changes separately from processor versions.

| Field | Type |
|---|---|
| `version_num` | VARCHAR(32) |

## processing_runs

Primary key `id`

One attempt to process an activity or health day. [Processing](../runin/process.py) records the logical resource key, processor and algorithm version, UTC start and finish, and running, completed or failed status. The finish can be absent while running. Quality flags include sanitized failure codes. Multiple attempts can refer to the same resource.

| Field | Type |
|---|---|
| `id` | INTEGER |
| `resource_key` | TEXT |
| `processor` | TEXT |
| `processor_version` | TEXT |
| `started_at` | TEXT |
| `finished_at` | TEXT |
| `status` | TEXT |
| `quality_flags` | TEXT |

## processing_inputs

Primary key `processing_run_id, raw_object_id`

One archive input used by one attempt. Join raw_object_id to raw.sqlite raw_objects.id across databases. Reuse across attempts is possible. Follow processing_id from the current activity or daily row to find its actual inputs.

References `processing_run_id` → `processing_runs.id`.

| Field | Type |
|---|---|
| `processing_run_id` | INTEGER |
| `raw_object_id` | INTEGER |

## activities

Primary key `activity_id`

One Garmin run. [Normalization](../runin/normalize.py) takes ID, local date, subtype, distance, elapsed wall time, timer time, moving time, HR, total step cadence, elevation gain and loss, training load, aerobic and anaerobic effect scores and energy (kcal) from the activity summary. Only treadmill_running maps to treadmill. FIT start prefers session, then first lap, then first record. Detail supplies time zone, title and description (summary fallback for text) and ratings. Divide rpe_raw by ten. Feel values 0/25/50/75/100 mean Very bad/Bad/Normal/Good/Very good. Preserve zero. Missing text and ratings are optional.

References `processing_id` → `processing_runs.id`.

| Field | Type |
|---|---|
| `activity_id` | INTEGER |
| `local_date` | TEXT |
| `start_utc` | TEXT |
| `timezone` | TEXT |
| `title` | TEXT |
| `description` | TEXT |
| `subtype` | TEXT |
| `environment` | TEXT |
| `distance_m` | REAL |
| `elapsed_s` | REAL |
| `timer_s` | REAL |
| `moving_s` | REAL |
| `avg_hr` | REAL |
| `max_hr` | REAL |
| `avg_cadence_spm` | REAL |
| `ascent_m` | REAL |
| `descent_m` | REAL |
| `load` | REAL |
| `aerobic_effect` | REAL |
| `anaerobic_effect` | REAL |
| `calories` | REAL |
| `feel_raw` | INTEGER |
| `rpe_raw` | INTEGER |
| `processing_id` | INTEGER |

## activity_laps

Primary key `activity_id, lap_number`

One FIT lap in file order, numbered from 1, including warm-up, work, recovery and cooldown. Elapsed and timer times are lap durations. Distance, HR and cadence summaries cover the whole lap. Enhanced average speed is preferred. Trigger and intensity are device labels. fields_json retains the decoded message, including avg_temperature (°C) on 7,480 laps. The Intervals pace fallback uses 1,000 × timer seconds / metres, then 1,000 / average speed for positive inputs.

References `activity_id` → `activities.activity_id`.

| Field | Type |
|---|---|
| `activity_id` | INTEGER |
| `lap_number` | INTEGER |
| `start_utc` | TEXT |
| `elapsed_s` | REAL |
| `timer_s` | REAL |
| `distance_m` | REAL |
| `avg_hr` | REAL |
| `max_hr` | REAL |
| `avg_cadence_spm` | REAL |
| `avg_speed_mps` | REAL |
| `trigger_type` | TEXT |
| `intensity` | TEXT |
| `fields_json` | TEXT |

## activity_samples

Primary key `activity_id, sequence`

One FIT record, indexed from zero in recording order. Elapsed time is timestamp minus FIT start, including pauses. Distance is cumulative. Prefer enhanced speed, altitude and respiration. Convert semicircles to degrees by multiplying by 180 / 2³¹. Zero HR becomes NULL. Step cadence is twice the sum of FIT cadence and optional fractional cadence. The same conversion applies to lap summaries. Power, running dynamics, position, respiration and watch temperature depend on device availability. extra_json retains residual decoded fields. No resampling or gap filling.

References `activity_id` → `activities.activity_id`.

| Field | Type |
|---|---|
| `activity_id` | INTEGER |
| `sequence` | INTEGER |
| `timestamp_utc` | TEXT |
| `elapsed_s` | REAL |
| `distance_m` | REAL |
| `hr_bpm` | INTEGER |
| `cadence_spm` | REAL |
| `speed_mps` | REAL |
| `altitude_m` | REAL |
| `latitude_deg` | REAL |
| `longitude_deg` | REAL |
| `power_w` | REAL |
| `ground_contact_ms` | REAL |
| `vertical_oscillation_mm` | REAL |
| `vertical_ratio_pct` | REAL |
| `step_length_mm` | REAL |
| `contact_balance_pct` | REAL |
| `temperature_c` | REAL |
| `respiration_brpm` | REAL |
| `extra_json` | TEXT |

## timer_events

Primary key `activity_id, sequence`

One FIT timer event. Sequence is the original zero-based event index so gaps are expected. Start and stop variants delimit active windows. [Training](../runin/training.py) assumes active from zero if the first event is absent or is not a start, and closes open windows at the end.

References `activity_id` → `activities.activity_id`.

| Field | Type |
|---|---|
| `activity_id` | INTEGER |
| `sequence` | INTEGER |
| `timestamp_utc` | TEXT |
| `event_type` | TEXT |

## daily_health

Primary key `day`

One processed Garmin calendar day. [Normalization](../runin/normalize.py) combines daily summary, sleep and HRV inputs, which can arrive separately. Stress and Body Battery are Garmin scores and changes in points. Steps are counts. Respiration is waking average, SpO₂ daily average. HRV contains last-night and weekly averages, balanced baseline lower and upper bounds and Garmin status. Negative stress, resting HR and HRV averages are discarded, as are zero resting HR and zero nightly HRV.

References `processing_id` → `processing_runs.id`.

| Field | Type |
|---|---|
| `day` | TEXT |
| `resting_hr` | REAL |
| `stress_avg` | REAL |
| `stress_max` | REAL |
| `battery_high` | REAL |
| `battery_low` | REAL |
| `battery_charged` | REAL |
| `battery_drained` | REAL |
| `steps` | INTEGER |
| `active_kcal` | REAL |
| `spo2_pct` | REAL |
| `respiration_brpm` | REAL |
| `hrv_ms` | REAL |
| `hrv_week_ms` | REAL |
| `hrv_low_ms` | REAL |
| `hrv_high_ms` | REAL |
| `hrv_status` | TEXT |
| `processing_id` | INTEGER |

## sleep

Primary key `day`

One available sleep summary per Garmin day. Metadata-only responses are skipped. Start and end are UTC, duration and stage times come directly from Garmin, score is the overall sleep score. Negative duration and score are discarded. Mean sleeping HR and breathing rate are separate from daily readings.

References `day` → `daily_health.day`.

| Field | Type |
|---|---|
| `day` | TEXT |
| `start_utc` | TEXT |
| `end_utc` | TEXT |
| `duration_s` | INTEGER |
| `score` | INTEGER |
| `deep_s` | INTEGER |
| `light_s` | INTEGER |
| `rem_s` | INTEGER |
| `awake_s` | INTEGER |
| `avg_hr` | REAL |
| `respiration_brpm` | REAL |

## hrv_samples

Primary key `day, sequence`

One Garmin HRV reading for the reporting day, indexed from zero. Timestamp is the reading time. Nonpositive HRV becomes NULL. These are device readings, not raw beat intervals.

References `day` → `daily_health.day`.

| Field | Type |
|---|---|
| `day` | TEXT |
| `sequence` | INTEGER |
| `timestamp_utc` | TEXT |
| `hrv_ms` | REAL |

## workout_families

Primary key `family`

One family code produced by the [workout parser](../runin/workouts.py). Basis gives the unit of nominal work length, s for seconds or m for metres. A family may describe a multi-block plan. It does not identify a unique workout.

| Field | Type |
|---|---|
| `family` | TEXT |
| `basis` | TEXT |
| `work_length` | INTEGER |

## workouts

Primary key `activity_id`

One classification per run, including unclassified runs. Title, description and laps supply category, family, confidence status and flags. Environment follows activities. Treadmill incline defaults to zero when absent, distinguished by incline_source. Reported recovery is the first parsed pause, typical recovery the median of measured pauses. Completed reps count identified efforts. Missing structure can leave family and recovery fields empty.

References `family` → `workout_families.family`, `activity_id` → `activities.activity_id`.

| Field | Type |
|---|---|
| `activity_id` | INTEGER |
| `family` | TEXT |
| `category` | TEXT |
| `status` | TEXT |
| `environment` | TEXT |
| `incline_pct` | REAL |
| `incline_source` | TEXT |
| `reported_recovery_s` | REAL |
| `typical_recovery_s` | REAL |
| `completed_reps` | INTEGER |
| `flags` | TEXT |

## workout_intervals

Primary key `activity_id, rep`

One identified effort, numbered from 1 within a workout. Join to activity_laps by (activity_id, lap_number). Block separates progression phases. Duration is elapsed lap time. [Window rules](reference.md#work-interval-calculations) skip 60 seconds for nominal durations of at least 180 seconds, using actual duration if no nominal time exists. Include second 60. A transition sample belongs to the ending lap. Counts and arithmetic means use independent valid samples. Empty windows yield NULL. Mean FIT cadence preserves fractional steps, while mean_cadence_spm averages twice the integer cycles per sample for historical comparison. Peak HR uses the entire effort.

Recovery duration and minimum HR use the following lap between efforts. Nominal recovery uses the reported block pause or block median. Deviation flags differences over 10 seconds. Recorded pace is 1,000 × timer (elapsed fallback) / distance. Reported pace comes from text. Effective pace uses reported values on treadmill and recorded values outdoors. A missing treadmill value can leave effective pace NULL even when the UI displays a recorded fallback.

References `activity_id` → `activity_laps.activity_id`, `lap_number` → `activity_laps.lap_number`, `activity_id` → `workouts.activity_id`.

| Field | Type |
|---|---|
| `activity_id` | INTEGER |
| `rep` | INTEGER |
| `block` | INTEGER |
| `lap_number` | INTEGER |
| `start_utc` | TEXT |
| `duration_s` | REAL |
| `window_offset_s` | INTEGER |
| `hr_count` | INTEGER |
| `cadence_count` | INTEGER |
| `mean_hr` | REAL |
| `max_hr` | REAL |
| `mean_cadence_spm` | REAL |
| `mean_fit_cadence_spm` | REAL |
| `recovery_s` | REAL |
| `min_recovery_hr` | REAL |
| `nominal_recovery_s` | REAL |
| `recovery_deviation` | INTEGER |
| `recorded_pace_s_km` | REAL |
| `reported_pace_s_km` | REAL |
| `effective_pace_s_km` | REAL |

## lactate_measurements

Primary key `id`

One distinct reported rep and concentration per workout, with a surrogate ID. The parser combines agreeing shorthand and table sources. reported_rep preserves the source number. Join on (activity_id, rep) only for linked status. Out-of-range readings can lack rep and conflicting readings can retain rep. Exclude both from plots. Units are mmol/L.

References `activity_id` → `workout_intervals.activity_id`, `rep` → `workout_intervals.rep`, `activity_id` → `workouts.activity_id`.

| Field | Type |
|---|---|
| `id` | INTEGER |
| `activity_id` | INTEGER |
| `rep` | INTEGER |
| `reported_rep` | INTEGER |
| `mmol_l` | REAL |
| `source` | TEXT |
| `status` | TEXT |

## races

Primary key `activity_id`

One race identified by [race parsing](../runin/races.py). Name and category come from caption and distance evidence. Official distance is the event distance. A unique text result supplies official seconds and pace (1,000 × seconds / metres). Missing or conflicting results leave official metrics empty. Recorded time uses the retained race window when trimmed, otherwise elapsed then timer. The two optional boundaries are seconds from FIT activity start. Check result_source before comparing.

References `activity_id` → `workouts.activity_id`.

| Field | Type |
|---|---|
| `activity_id` | INTEGER |
| `name` | TEXT |
| `category` | TEXT |
| `official_distance_m` | REAL |
| `official_time_s` | INTEGER |
| `recorded_time_s` | REAL |
| `result_source` | TEXT |
| `official_pace_s_km` | REAL |
| `race_start_s` | REAL |
| `race_end_s` | REAL |

## race_splits

Primary key `activity_id, split_number`

One kilometre or final partial split, numbered from 1. Interpolate crossing time between adjacent usable cumulative distances on the race elapsed clock, with distance and time rebased at a trimmed start. Subtract the previous crossing for split time. Average HR and normalized cadence independently across the full split. Peak HR is the highest valid bpm in the same split, or NULL without readings. No ramp-up exclusion. The current writer leaves mean_fit_cadence_spm empty.

References `activity_id` → `races.activity_id`.

| Field | Type |
|---|---|
| `activity_id` | INTEGER |
| `split_number` | INTEGER |
| `distance_m` | REAL |
| `split_s` | REAL |
| `cumulative_s` | REAL |
| `mean_hr` | REAL |
| `mean_cadence_spm` | REAL |
| `mean_fit_cadence_spm` | REAL |
| `max_hr` | INTEGER |

## zone_definitions

Primary key `raw_id`

One archived Garmin zone configuration. raw_id links to raw.sqlite raw_objects.id. observed_at is retrieval time, not the effective start date. Prefer RUNNING over DEFAULT. Five strictly increasing floors are inclusive lower HR bounds in bpm. Maximum HR is supplied separately.

| Field | Type |
|---|---|
| `raw_id` | INTEGER |
| `observed_at` | TEXT |
| `sport` | TEXT |
| `floor1` | INTEGER |
| `floor2` | INTEGER |
| `floor3` | INTEGER |
| `floor4` | INTEGER |
| `floor5` | INTEGER |
| `max_hr` | INTEGER |

## zone_coverage

Primary key `activity_id`

One allocation audit per processed activity. [Training](../runin/training.py) selects the most recent definition observed by start time or the earliest available with assumed set to 1. Version identifies the allocation algorithm. Unallocated and overcount metres separate positive and negative summary distance minus allocated distance, ignoring discrepancies under 0.01 m. Timer difference is summary timer minus active-window seconds.

References `definition_id` → `zone_definitions.raw_id`, `activity_id` → `activities.activity_id`.

| Field | Type |
|---|---|
| `activity_id` | INTEGER |
| `definition_id` | INTEGER |
| `assumed` | INTEGER |
| `version` | INTEGER |
| `unallocated_m` | REAL |
| `overcount_m` | REAL |
| `timer_difference_s` | REAL |

## activity_zones

Primary key `activity_id, zone`

One total per activity and bucket, I1 through I5 plus Unknown. Allocate active overlap between consecutive records using the earlier HR if both HR values exist, the entire interval is active and the gap is at most five seconds. Below I1, gaps and unassigned timer time go to Unknown. Time is capped at timer duration. Only continuous active intervals with nondecreasing distance contribute metres. No timeline is stored.

References `activity_id` → `zone_coverage.activity_id`.

| Field | Type |
|---|---|
| `activity_id` | INTEGER |
| `zone` | TEXT |
| `duration_s` | REAL |
| `distance_m` | REAL |

## weight_measurements

Primary key `timestamp_utc`

One weigh-in per UTC timestamp, with Garmin calendar day. [Training](../runin/training.py) skips missing or nonpositive weight and divides grams by 1,000. BMI is kg/m². Composition percentages are optional. fields_json retains the source row. raw_id references raw.sqlite raw_objects.id and newer archive IDs supersede older measurements at the same timestamp.

| Field | Type |
|---|---|
| `timestamp_utc` | TEXT |
| `day` | TEXT |
| `weight_kg` | REAL |
| `bmi` | REAL |
| `body_fat_pct` | REAL |
| `body_water_pct` | REAL |
| `fields_json` | TEXT |
| `raw_id` | INTEGER |
