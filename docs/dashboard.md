# Dashboard guide

Open the [local dashboard](http://localhost:8080/) or download the [standalone demo](demo.html). The demo uses fictional workouts and map tiles. Its sync controls are disabled.

| Tab | What to try |
| --- | --- |
| Training | Review today's readings, compare annual totals and select a week to see volume and zone distribution. |
| Intervals | Find up to eight workouts on the same surface. Compare reps and inspect the heart rate versus pace scatter plot. |
| Sessions | Compare up to four full recordings. Align them at workout start or at the first recognized effort. |
| Long runs | Expand a run for the route, elevation profile and kilometre splits. The summary uses the same colour and temperature category as Sessions, based on the whole workout. Missing readings leave the field blank. The distance threshold is configurable. |
| Races | Filter official results, inspect personal bests and trace the course against the elevation profile. |
| Health | Change the time range to inspect daily readings or longer-term averages. |

## Date ranges

The shared filter offers 1M, 3M, 5M, 1Y and All time (default). Each rolling period includes today and starts the day after the corresponding date in the earlier month. If that date does not exist, the period starts on the first of the following month. Today's readings, all-time personal bests and annual totals keep their own time spans. See the [README](../README.md) for detailed controls and [calculation rules](reference.md).

For example, 1M ending on 31 March includes 1–31 March. Health shows daily readings for the month filters, seven-day averages for 1Y and 28-day averages for All time.

## Long runs

**Compare runs.** Both charts exclude treadmill runs. You can still expand them in the monthly list. The two trend charts share a date axis and cursor. Each point represents one qualifying run. The pace slider starts at 4:45–5:05/km and uses whole-run timer time divided by total distance. Drag either handle to change the range. Select temperature categories to narrow the comparison or **All categories** to reset. **Unknown** appears when a qualifying run has no temperature label.

**Read the charts.** Toggle **First third** to show or hide the reference in the average heart rate chart. **Middle third** and **Final third** affect both charts. Hover over a point to see the value and the pace of that section. If a listed run is missing from the charts, check the filters and [drift coverage requirements](reference.md#heart-rate-drift).

**Inspect one run.** Expand a monthly entry to see pace, heart rate, elevation and kilometre splits. On GPS runs, move over a chart or the route to read the measurements at that distance. Drag the zoomed map to pan and choose **Fit route** to reset. The same map controls work in Races.
