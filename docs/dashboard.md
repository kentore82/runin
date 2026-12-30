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

The shared filter offers 1M, 3M, 5M, 1Y and All time (default). Each rolling period includes today and starts the day after the corresponding date in the earlier month. If that date does not exist, the period starts on the first of the following month. Today's readings, all-time personal bests and annual totals keep their own time spans. See the [README](../README.md) for detailed controls and [calculation rules](reference.md).

Long-run details show pace and heart rate above the elevation profile. Move over either chart or the route to inspect distance, elevation, heart rate and pace under the map. After a 2 km warm-up, the remaining distance is divided into three equal sections. Each section is labelled with average pace and heart rate. The middle and final sections also show drift relative to the first. Positive drift means less distance per heartbeat. A section needs usable paired data for at least 90% of its distance to contribute a drift value.

The long-run trend follows the selected date range. Each point is one run. The pace filter starts at 4:45–5:05/km. Adjust the fastest and slowest allowed pace using the two slider handles. The outer limits include all paces in the selected date range with calculated drift. The filter uses average pace for the whole run, calculated from running time and total distance. Select any combination of colour-coded temperature categories, or choose All categories to reset the filter. The colours match the long-run details. Use the shared legend to show or hide sections. First third controls the reference section in the average heart rate chart. Middle third and Final third control both charts. The charts share the filters, date axis and cursor. Lines connect consecutive measurements in each series. Hover over a point to see its value and average pace for that section.
