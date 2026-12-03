from collections import Counter, defaultdict
from dataclasses import asdict

from ..storage import Problem, many
from .contracts import CURRENT, LEGACY, AttendanceHistoryFeature, AttendanceHistoryObservation


def reconcile(existing, supplied):
    catalogue = {}
    historical = {}
    broken = set()
    assignment_sheet_rejects = {}
    positions = defaultdict(list)
    for content in existing:
        ontime_stat_sample = AttendanceHistoryObservation(**content)
        historical[ontime_stat_sample.unique_key] = ontime_stat_sample
    for line, content in enumerate(many(supplied, 'rows'), 1):
        try:
            item = AttendanceHistoryObservation.read(content)
        except Problem as error:
            assignment_sheet_rejects[line] = error.code
            continue
        coach_ref = item.unique_key
        positions[coach_ref].append(line)
        original = historical.get(coach_ref, catalogue.get(coach_ref))
        if original is None:
            catalogue[coach_ref] = item
        elif original != item:
            broken.add(coach_ref)
    reject = {position:'conflicting_observation' for code in broken for position in positions[code]}
    for coach_ref in broken:
        catalogue.pop(coach_ref, None)
    complete = historical | catalogue
    return [asdict(complete[identity]) for identity in sorted(complete)], [
        {'row':num,'reason':msg} for num,msg in sorted((reject|assignment_sheet_rejects).items())]


def normalized(roster_row, settings):
    if roster_row.schema == 2 and roster_row.unit == CURRENT:
        ontime_stat_value = roster_row.value
    elif roster_row.schema == 1 and roster_row.unit == LEGACY:
        ontime_stat_value = roster_row.value * settings['legacy_factor']
    else:
        return None
    if not 0 <= ontime_stat_value <= settings['signal_max']:
        return None
    return round(ontime_stat_value, 8)


def select(roster_history, at, ontime_stat_baseline, settings):
    reverse = sorted(roster_history, key=lambda roster_row: -roster_row.sampled)
    reasons = {'no_observation_as_of': 0, 'expired_observation': 0, 'incompatible_schema': 0}
    ready = []
    for ontime_stat_value in reverse:
        if ontime_stat_value.received > at or ontime_stat_value.sampled > at:
            reasons['no_observation_as_of'] += 1
        elif ontime_stat_value.sampled <= at - settings['feature_ttl']:
            reasons['expired_observation'] += 1
        else:
            measure = normalized(ontime_stat_value, settings)
            if measure is None:
                reasons['incompatible_schema'] += 1
            else:
                ready.append((ontime_stat_value, measure))
    if ready:
        return live_feature(ready, at, settings)
    failure = next((tag for tag in reversed(reasons) if reasons[tag]), 'no_observation_as_of')
    return AttendanceHistoryFeature(ontime_stat_baseline, 'baseline', None, failure)


def live_feature(usable, at, settings):
    authority = settings['preferred_observer']
    roster_row, ontime_stat_value = max(usable, key=lambda item: (item[0].origin == authority, item[0].sampled,
                                                item[0].schema, item[0].received, item[0].origin))
    label = 'registered_origin' if roster_row.origin == authority else 'other_origin'
    return AttendanceHistoryFeature(ontime_stat_value, label, at - roster_row.sampled, None, ((roster_row.origin, roster_row.sampled),))


def partition_observations(roster_version, requested):
    """Bridge one edition to the current possible items and drop all unrelated histories."""
    coach_candidates = {coach.roster_position: [] for coach in requested}
    for snapshot in roster_version.value or ():
        coach_ref = snapshot['roster_position']
        if coach_ref in coach_candidates:
            coach_candidates[coach_ref].append(AttendanceHistoryObservation(**snapshot))
    return coach_candidates


def selection_counts(ontime_stat_signals):
    active = {key: ontime_stat_feature for key, ontime_stat_feature in ontime_stat_signals.items() if ontime_stat_feature.reason is None}
    unavailable = [key for key in sorted(ontime_stat_signals) if key not in active]
    report = {'coach_has_no_recent_checkin': unavailable}
    report['punctuality_pct'] = max((item.value for item in active.values()),default=None)
    sessions = [key for key,ontime_stat_value in active.items() if ontime_stat_value.value>=90]
    all_punctual = [session.value for session in active.values()]
    report['consistent_checkins'] = sorted(sessions)
    report['coach_pool_punctuality_pct'] = round(sum(all_punctual)/len(all_punctual),4) if all_punctual else None
    report['needs_attendance_review'] = sorted(key for key,ontime_stat_value in ontime_stat_signals.items() if ontime_stat_value.value<80)
    return report


def freshness(ontime_stat_signals, horizon):
    updated = []
    near_expiry = []
    unsampled = []
    for reference, measurement in sorted(ontime_stat_signals.items()):
        if measurement.age is None:
            unsampled.append(reference)
            continue
        if measurement.age * 2 >= horizon:
            near_expiry.append(reference)
        else:
            updated.append(reference)
    return {'within_half_ttl': updated, 'older_readings': near_expiry, 'baseline_only': unsampled}
