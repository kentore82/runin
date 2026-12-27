"""Map Garmin records into unit-labelled rows without inferring missing measurements."""
import io
import json
import zipfile
from datetime import datetime, timezone

from garmin_fit_sdk import Decoder, Stream

from runin.archive import RUN_TYPES, sleep_metadata_only


def utc(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        value = datetime.fromtimestamp(value / 1000, timezone.utc)
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def decode(payload, *, manual=False):
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        files = [f for f in archive.infolist() if f.filename.lower().endswith(".fit")]
        if len(files) != 1 or files[0].file_size > 64 * 1024 * 1024:
            raise ValueError("fit_archive")
        data = bytearray(archive.read(files[0]))
    # The SDK consumes the stream while verifying the CRC. Decode from byte zero.
    if not Decoder(Stream.from_byte_array(data)).check_integrity():
        raise ValueError("fit_integrity")
    messages, errors = Decoder(Stream.from_byte_array(data)).read()
    # Manually entered runs can have a valid session and laps but no sensor stream.
    summary_only = manual and any(s.get("start_time") for s in messages.get("session_mesgs", [])[:1])
    if errors or (not messages.get("record_mesgs") and not summary_only):
        raise ValueError("fit_decode")
    return messages


def cadence(record, prefix=""):
    # Running FIT cadence is cycles/min. Garmin JSON already reports steps/min.
    cycles = record.get(prefix + "cadence")
    if cycles is None:
        return None
    return 2 * (cycles + (record.get(prefix + "fractional_cadence") or 0))


def degrees(semicircles):
    return None if semicircles is None else semicircles * 180 / 2**31


def sample(activity_id, seq, start, r):
    fields = dict(r)
    timestamp = fields.pop("timestamp")
    spm = cadence(fields)
    fields.pop("cadence", None)
    fields.pop("fractional_cadence", None)

    def take(key, fallback=None):
        value = fields.pop(key, None)
        return fields.pop(fallback, None) if value is None and fallback else value

    return dict(
        activity_id=activity_id, sequence=seq, timestamp_utc=utc(timestamp),
        elapsed_s=(timestamp - start).total_seconds(), distance_m=take("distance"),
        hr_bpm=take("heart_rate") or None, cadence_spm=spm,
        speed_mps=take("enhanced_speed", "speed"), altitude_m=take("enhanced_altitude", "altitude"),
        latitude_deg=degrees(take("position_lat")), longitude_deg=degrees(take("position_long")),
        power_w=take("power"), ground_contact_ms=take("stance_time"),
        vertical_oscillation_mm=take("vertical_oscillation"), vertical_ratio_pct=take("vertical_ratio"),
        step_length_mm=take("step_length"), contact_balance_pct=take("stance_time_balance"),
        temperature_c=take("temperature"), respiration_brpm=take("enhanced_respiration_rate", "respiration_rate"),
        extra_json=json.dumps(fields, default=str, separators=(",", ":")),
    )


def activity_rows(inputs, processing_id):
    summary = json.loads(inputs["activity_summary"])
    detail = json.loads(inputs["activity_detail"])
    info = detail["summaryDTO"]
    aid = summary["activityId"]
    kind = summary["activityType"]["typeKey"]
    if kind not in RUN_TYPES or detail["activityId"] != aid:
        raise ValueError("activity_identity")
    messages = decode(inputs["activity_fit"], manual=summary.get("manualActivity") is True)
    laps = messages.get("lap_mesgs", [])
    records = messages.get("record_mesgs", [])
    start = (messages.get("session_mesgs") or [{}])[0].get("start_time") or (
        laps[0]["start_time"] if laps else records[0]["timestamp"]
    )
    activity = dict(
        activity_id=aid, local_date=summary["startTimeLocal"][:10], start_utc=utc(start),
        timezone=(detail.get("timeZoneUnitDTO") or {}).get("timeZone"),
        title=detail.get("activityName", summary.get("activityName")),
        description=detail.get("description", summary.get("description")), subtype=kind,
        environment="treadmill" if kind == "treadmill_running" else "outdoors",
        distance_m=summary.get("distance"), elapsed_s=summary.get("elapsedDuration"),
        timer_s=summary.get("duration"), moving_s=summary.get("movingDuration"),
        avg_hr=summary.get("averageHR"), max_hr=summary.get("maxHR"),
        avg_cadence_spm=summary.get("averageRunningCadenceInStepsPerMinute"),
        ascent_m=summary.get("elevationGain"), descent_m=summary.get("elevationLoss"),
        load=summary.get("activityTrainingLoad"), aerobic_effect=summary.get("aerobicTrainingEffect"),
        anaerobic_effect=summary.get("anaerobicTrainingEffect"), calories=summary.get("calories"),
        feel_raw=info.get("directWorkoutFeel"), rpe_raw=info.get("directWorkoutRpe"),
        processing_id=processing_id,
    )
    return {
        "activities": [activity],
        "activity_laps": [dict(
            activity_id=aid, lap_number=i, start_utc=utc(lap["start_time"]),
            elapsed_s=lap.get("total_elapsed_time"), timer_s=lap.get("total_timer_time"),
            distance_m=lap.get("total_distance"), avg_hr=lap.get("avg_heart_rate"),
            max_hr=lap.get("max_heart_rate"), avg_cadence_spm=cadence(lap, "avg_"),
            avg_speed_mps=lap.get("enhanced_avg_speed", lap.get("avg_speed")),
            trigger_type=lap.get("lap_trigger"), intensity=lap.get("intensity"),
            fields_json=json.dumps(lap, default=str),
        ) for i, lap in enumerate(laps, 1)],
        "activity_samples": [sample(aid, i, start, r) for i, r in enumerate(records)],
        "timer_events": [dict(activity_id=aid, sequence=i, timestamp_utc=utc(e["timestamp"]),
                              event_type=e["event_type"])
                         for i, e in enumerate(messages.get("event_mesgs", [])) if e.get("event") == "timer"],
    }


def valid(value):
    return value if value is not None and value >= 0 else None


def health_rows(inputs, processing_id, day):
    d = json.loads(inputs.get("daily_summary", "{}"))
    sleep = json.loads(inputs.get("sleep", "{}"))
    if sleep_metadata_only(sleep):
        sleep = {}
    hrv = json.loads(inputs.get("hrv", "{}"))
    h = hrv.get("hrvSummary") or {}
    baseline = h.get("baseline") or {}
    if any(row and row.get("calendarDate") != day for row in (d, sleep, h)):
        raise ValueError("health_date")
    daily = dict(
        day=day, resting_hr=valid(d.get("restingHeartRate")) or None,
        stress_avg=valid(d.get("averageStressLevel")), stress_max=valid(d.get("maxStressLevel")),
        battery_high=d.get("bodyBatteryHighestValue"), battery_low=d.get("bodyBatteryLowestValue"),
        battery_charged=d.get("bodyBatteryChargedValue"), battery_drained=d.get("bodyBatteryDrainedValue"),
        steps=d.get("totalSteps"), active_kcal=d.get("activeKilocalories"),
        spo2_pct=d.get("averageSpo2"), respiration_brpm=d.get("avgWakingRespirationValue"),
        hrv_ms=valid(h.get("lastNightAvg")) or None, hrv_week_ms=valid(h.get("weeklyAvg")),
        hrv_low_ms=baseline.get("balancedLow"), hrv_high_ms=baseline.get("balancedUpper"),
        hrv_status=h.get("status"), processing_id=processing_id,
    )
    score = (sleep.get("sleepScores") or {}).get("overall") or {}
    return {
        "daily_health": [daily],
        "sleep": [dict(
            day=day, start_utc=utc(sleep.get("sleepStartTimestampGMT")),
            end_utc=utc(sleep.get("sleepEndTimestampGMT")), duration_s=valid(sleep.get("sleepTimeSeconds")),
            score=valid(score.get("value")), deep_s=sleep.get("deepSleepSeconds"),
            light_s=sleep.get("lightSleepSeconds"), rem_s=sleep.get("remSleepSeconds"),
            awake_s=sleep.get("awakeSleepSeconds"), avg_hr=sleep.get("avgHeartRate"),
            respiration_brpm=sleep.get("averageRespirationValue"),
        )] if sleep else [],
        "hrv_samples": [dict(day=day, sequence=i, timestamp_utc=utc(r["readingTimeGMT"]),
                             hrv_ms=valid(r.get("hrvValue")) or None)
                        for i, r in enumerate(hrv.get("hrvReadings") or [])],
    }
