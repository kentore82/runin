# Workout calculations

## Comparing interval workouts

Compare sessions with similar surfaces, work durations and recovery patterns. The Intervals tab groups by repetition. Sessions uses elapsed time and can align workouts at the first detected rep.

## Work interval calculations

For recognized work intervals lasting at least three minutes, the processor skips the first minute when computing mean heart rate and cadence. It uses the planned duration when available, otherwise the measured interval length. Shorter reps use the whole work window.

Include the sample at second 60 when skipping the first minute. At lap transitions, assign the boundary sample to the ending lap. Peak heart rate uses the whole effort. Recovery minimum uses the following recovery lap between efforts. Missing sensor readings are excluded. The final effort has no subsequent inter-rep recovery. Unparsed laps retain whole-lap averages.

## FIT validation

The processor stores native cadence separately from the comparison cadence, which rounds each sample down to an even step count before averaging. Treadmill comparisons use reported work paces when available. Watch pace comes from lap time and distance. Missing and disputed lactate readings stay blank.

Use [synthetic boundary tests](../tests/test_workouts.py) for regression testing. For a private comparison with a personal protocol, keep any original files and expected measurements under the ignored `private/` directory.

## Lactate trends

The tab uses linked readings from verified or inferred workouts in `/api/form`. One dot represents one measured rep. Lactate is in mmol/L. Charts label whole mmol/L values from 1 through 4, extending to the next whole value to contain readings outside that range. Unlabeled dotted gridlines mark half units. Unlabeled 0.2 mmol/L marks appear when space allows. Effective pace is stored in seconds per kilometre, and mean rep HR is in bpm using the [interval window](#work-interval-calculations). Effective pace uses reported treadmill pace and recorded outdoor pace. Scatter plot trend curves fit a line to the natural log of the positive, visible lactate readings and exponentiate the result. A fit needs at least two distinct x values and spans only their observed range. All three charts exclude treadmill workouts with a stored incline above 0%. The timeline and pace scatter chart require effective pace. The heart-rate scatter chart requires mean rep HR. The latest workout bubbles and readings table use recorded rep pace when effective pace is missing. Max HR uses the whole rep. Missing pace or heart rate appears as a dash. The readings table uses the Intervals [watch temperature categories](#watch-temperature) for each rep and leaves missing categories blank.

## Watch temperature

Sessions and Long runs classify the unrounded arithmetic mean of all available watch temperature samples, including warm-up and cooldown. Zero is a valid reading. Intervals applies the same thresholds to the recorded average of each lap. The watch reading can differ from ambient temperature.

| Category | Outdoors (°C) | Treadmill (°C) |
| --- | --- | --- |
| Very cool | Below 14 | Below 18 |
| Cool | 14 to under 17 | 18 to under 21 |
| Moderate | 17 to under 20 | 21 to under 23 |
| Warm | 20 to under 23 | 23 to under 25 |
| Very warm | 23 to under 26 | 25 to under 27 |
| Hot | 26 and above | 27 and above |

Missing temperatures or unsupported surfaces leave the detail label blank. The trend filter groups those runs under **Unknown**.

## Heart rate drift

The [dashboard calculations](../runin/dashboard.py) skip the first 2 km and split the remaining recorded distance into three equal parts. For a 20 km recording, the reference covers km 2–8, the middle section km 8–14 and the final section km 14–20.

For each section, divide valid distance in metres by estimated heartbeats to get metres per beat. Estimate beats by integrating heart rate over time in seconds and dividing by 60. Compare each later section with the reference using `drift (%) = 100 × (1 − section efficiency / reference efficiency)`. A decrease from 1.50 to 1.425 metres per beat gives +5% drift. The API returns a fraction (0.05 in this example). The dashboard displays a percentage.

- Use consecutive samples with distance and elapsed time. Require positive HR at both ends, a time gap greater than zero and at most 10 seconds, and forward speed up to 12 m/s.
- Split segments at section boundaries. Interpolate heart rate linearly and weight it by elapsed time. Section pace is valid seconds per kilometre of valid distance.
- Each section needs at least 90% distance coverage to calculate drift. A missing reference prevents both comparisons. Averages can still appear for partially covered sections.
- The trend excludes treadmill runs and requires a positive workout timer and valid drift for all three sections. The monthly list can therefore include runs absent from the trend even with all filters open.

See the [dashboard tests](../tests/test_dashboard.py) for synthetic comparisons between the trend, workout details and Sessions.
