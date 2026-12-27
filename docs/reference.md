# Comparing interval workouts

Compare sessions with similar surfaces, work durations and recovery patterns. The Intervals tab groups by repetition. Sessions uses elapsed time and can align workouts at the first detected rep.

## Work interval calculations

For recognized work intervals lasting at least three minutes, the processor skips the first minute when computing mean heart rate and cadence. It uses the planned duration when available, otherwise the measured interval length. Shorter reps use the whole work window.

Peak heart rate uses the whole effort. Recovery minimum uses the following recovery lap between efforts. Missing sensor readings are excluded. The final effort has no subsequent inter-rep recovery. Unparsed laps retain whole-lap averages.

## FIT validation

The processor stores native cadence separately from the comparison cadence, which rounds each sample down to an even step count before averaging. Treadmill comparisons use reported work paces when available. Watch pace comes from lap time and distance. Missing and disputed lactate readings stay blank.

Use [synthetic boundary tests](../tests/test_workouts.py) for regression testing. For a private comparison with a personal protocol, keep any original files and expected measurements under the ignored `private/` directory.
