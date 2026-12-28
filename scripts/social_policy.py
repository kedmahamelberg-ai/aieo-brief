"""Publication cadence shared by production, review delivery and approval checks."""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

ZONE = ZoneInfo('Europe/Amsterdam')
DAILY_TIMES = ('08:00', '12:00', '16:00', '20:00')
POLICY_VERSION = 'four-daily-posts-2026-12-13'


def four_daily(source_edition):
    return source_edition >= '2026-W50'


def news_count(source_edition):
    return 27 if four_daily(source_edition) else 14


def publication_week(now):
    local = now.astimezone(ZONE) if isinstance(now, datetime) else now
    if isinstance(local, datetime) and local.weekday() == 6 and local.hour >= 16:
        local += timedelta(days=1)
    return local.strftime('%G-W%V')


def first_post_date(monday, source_edition):
    # The approved December 28 extension occupies all four Monday slots.
    # Keep the edition and its approval keyed to the original ISO week.
    if source_edition == '2026-W52' and monday == date(2026, 12, 28):
        return date(2026, 12, 29)
    return monday


def roundup_time(monday, source_edition):
    return datetime.combine(first_post_date(monday, source_edition), time(12), tzinfo=ZONE)


def news_slots(monday, source_edition):
    if not four_daily(source_edition):
        return [(monday + timedelta(days=n // 2), ('10:00', '18:00')[n % 2]) for n in range(14)]
    start = first_post_date(monday, source_edition)
    days = (start + timedelta(days=n) for n in range(7))
    research_slot = (monday + timedelta(days=2), '12:00')
    return [(day, hour) for day in days for hour in DAILY_TIMES if (day, hour) != research_slot]


def schedule_errors(batch):
    if not four_daily(batch.get('source_edition', '')):
        return []
    topics = batch.get('topics', [])
    try:
        if any(not topic.get('hook', '').strip().endswith('?') for topic in topics):
            return ['Every first slide must be a question.']
        slots = [(topic['date'], topic['time']) for topic in topics]
        monday = date.fromisoformat(batch['publishing_week'] + '-1')
        if monday.strftime('%G-W%V') != batch['publishing_week']:
            return ['Publication slots do not match the approval week.']
        start = first_post_date(monday, batch['source_edition'])
        if batch['source_edition'] == '2026-W52':
            if monday != date(2026, 12, 28):
                return ['The December 21 to 27 edition belongs to publication week 2026-W53.']
            roundup = datetime.fromisoformat(batch['substack_post']['proposed_at'])
            if roundup.isoformat() != roundup_time(monday, batch['source_edition']).isoformat():
                return ['The W53 Substack roundup must follow the approved December 28 extension.']
        expected = {(str(start + timedelta(days=day)), time) for day in range(7) for time in DAILY_TIMES}
        if len(slots) != 28 or set(slots) != expected:
            return [f'Expected four distinct daily slots from {start} through {start + timedelta(days=6)}.']
        for platform in ('linkedin', 'facebook', 'instagram', 'substack_note'):
            items = [item for item in batch.get('items', []) if item.get('platform') == platform]
            if len(items) != 28 or {item['topic_id'] for item in items} != {topic['id'] for topic in topics}:
                return ['Each platform requires exactly one draft for each of the 28 slots.']
            for item in items:
                topic = next(topic for topic in topics if topic['id'] == item['topic_id'])
                actual = datetime.fromisoformat(item['scheduled_at'])
                expected_time = datetime.fromisoformat(topic['date'] + 'T' + topic['time']).replace(tzinfo=ZONE)
                if actual.isoformat() != expected_time.isoformat():
                    return ['A platform draft differs from its fixed Amsterdam posting slot.']
    except (KeyError, ValueError, TypeError, StopIteration):
        return ['Incomplete publication cadence metadata.']
    return []
