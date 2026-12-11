"""Tests for the meeting prefetch service (Phase 1 of PREFETCH_MEETINGS_BACKLOG).

Covers:
- WorkIQ JSON extraction (preamble + tail noise tolerated).
- Synthetic ID dedupe / upsert.
- Customer matching via website + contact-email domains.
- External-attendee flagging.
- TTL purge.
- Cache lookup helper used by the note-form attendee scrape.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from app.models import (
    Customer,
    CustomerContact,
    DismissedRecurringMeeting,
    PrefetchedMeeting,
    PrefetchedMeetingAttendee,
    Seller,
    db,
)
from app.services import meeting_prefetch


@pytest.fixture(autouse=True)
def isolate_calendar_diagnostics(tmp_path, monkeypatch):
    """Keep local calendar diagnostics out of the development logs."""
    from app.services import diagnostic_log

    log_path = tmp_path / 'diagnostic.jsonl'
    monkeypatch.setattr(diagnostic_log, 'LOG_DIR', str(tmp_path))
    monkeypatch.setattr(diagnostic_log, 'LOG_FILE', str(log_path))
    return log_path


@pytest.fixture(autouse=True)
def calendar_retry_delay():
    """Assert delayed retries without sleeping in unit tests."""
    with patch('app.services.meeting_prefetch.retry_time.sleep') as sleep:
        yield sleep


@pytest.fixture(autouse=True)
def disable_live_outlook_calendar():
    """Keep prefetch tests isolated from user's desktop Outlook profile."""
    with patch(
        'app.services.outlook_calendar.fetch_outlook_meetings_for_date',
        side_effect=RuntimeError('Outlook disabled in unit tests'),
    ):
        yield


# ---------------------------------------------------------------------------
# Sample WorkIQ-shaped responses
# ---------------------------------------------------------------------------

SAMPLE_RESPONSE = """
Below is every meeting on your calendar, structured exactly as you requested.

```json
[
  {
    "subject": "Redsail - Fabric Cadence",
    "start_time": "2026-04-22T13:00:00-05:00",
    "end_time": "2026-04-22T13:30:00-05:00",
    "organizer_email": "Martinez.Reynaldo@microsoft.com",
    "is_recurring": true,
    "attendees": [
      {"name": "Alex Blaine", "email": "Alex.Blaine@microsoft.com"},
      {"name": "Tammy Kroetch", "email": "Tammy.Kroetch@redsailtechnologies.com"},
      {"name": "Joe Smith", "email": "joe.smith@redsailtechnologies.com"}
    ]
  },
  {
    "subject": "INTERNAL: Mini Tab",
    "start_time": "2026-04-22T09:30:00-05:00",
    "end_time": "2026-04-22T10:00:00-05:00",
    "organizer_email": "acarlisle@microsoft.com",
    "is_recurring": false,
    "attendees": [
      {"name": "Alex Blaine", "email": "Alex.Blaine@microsoft.com"}
    ]
  }
]
```

If you want, I can re-emit this with Graph-exact field names.
"""


@pytest.fixture
def clean_prefetch_tables(app):
    """Wipe prefetch tables before and after each test."""
    with app.app_context():
        PrefetchedMeetingAttendee.query.delete()
        PrefetchedMeeting.query.delete()
        db.session.commit()
        yield
        PrefetchedMeetingAttendee.query.delete()
        PrefetchedMeeting.query.delete()
        db.session.commit()


@pytest.fixture
def redsail_customer(app, clean_prefetch_tables):
    """Customer matched by website domain to the sample meeting."""
    with app.app_context():
        c = Customer(name="Redsail Technologies",
                     tpid=910001,
                     website="https://redsailtechnologies.com")
        db.session.add(c)
        db.session.commit()
        yield c.id
        db.session.delete(db.session.get(Customer, c.id))
        db.session.commit()


# ---------------------------------------------------------------------------
# JSON extraction
# ---------------------------------------------------------------------------

class TestExtractJsonArray:
    def test_pulls_array_out_of_prose(self):
        items = meeting_prefetch._extract_json_array(SAMPLE_RESPONSE)
        assert len(items) == 2
        assert items[0]['subject'] == 'Redsail - Fabric Cadence'

    def test_raises_on_no_array(self):
        with pytest.raises(ValueError):
            meeting_prefetch._extract_json_array("nothing here")

    def test_raises_on_invalid_json(self):
        with pytest.raises(ValueError):
            meeting_prefetch._extract_json_array("[ {bad json} ]")

    def test_raises_on_empty_input(self):
        with pytest.raises(ValueError):
            meeting_prefetch._extract_json_array("")

    def test_accepts_confirmed_no_meetings_envelope(self):
        items = meeting_prefetch._extract_json_array(
            '```json\n'
            '{"calendar_query_status":"no_meetings","meetings":[],"error":null}\n'
            '```',
        )

        assert items == []

    def test_accepts_confirmed_meetings_envelope(self):
        items = meeting_prefetch._extract_json_array(
            '```json\n'
            '{"calendar_query_status":"meetings_found","meetings":['
            '{"subject":"Customer sync"}],"error":null}\n'
            '```',
        )

        assert items == [{'subject': 'Customer sync'}]

    @pytest.mark.parametrize('status,meetings', [
        ('no_meetings', []),
        ('meetings_found', [{
            'subject': 'Internal planning',
            'start_time': '2026-10-23T09:00:00-05:00',
            'organizer_email': 'seller@microsoft.com',
            'attendees': [],
        }]),
    ])
    @pytest.mark.parametrize('separator', ['\n', '\nCalendar checked.\n', '\n```\n```json\n'])
    @pytest.mark.parametrize('collapsed', [False, True])
    def test_accepts_equivalent_repeated_calendar_payloads(
        self, status, meetings, separator, collapsed,
    ):
        """WorkIQ can echo an identical result with underscores stripped from its fields."""
        first = {'calendar_query_status': status, 'meetings': meetings, 'error': None}
        second = first
        if collapsed:
            second = {
                'calendarquerystatus': status.replace('_', ''),
                'meetings': [
                    {key.replace('_', ''): value for key, value in meeting.items()}
                    for meeting in meetings
                ],
                'error': None,
            }
        response = f'```json\n{json.dumps(first)}{separator}{json.dumps(second)}\n```'

        assert meeting_prefetch._extract_json_array(response) == meetings

    def test_accepts_a_single_collapsed_empty_calendar_envelope(self):
        """A successful empty lookup stays unambiguous even with collapsed field names."""
        assert meeting_prefetch._extract_json_array(
            '{"calendarquerystatus":"nomeetings","meetings":[],"error":null}'
        ) == []

    def test_accepts_reordered_meetings_and_attendees_without_changing_original_order(self):
        """Array ordering is cosmetic; the first complete result remains authoritative."""
        meetings = [
            {'subject': 'Zulu sync', 'attendees': [
                {'name': 'Zed', 'email': 'zed@example.test'},
                {'name': 'Amy', 'email': 'amy@example.test'},
            ]},
            {'subject': 'Alpha sync', 'attendees': []},
        ]
        first = {'calendar_query_status': 'meetings_found', 'meetings': meetings, 'error': None}
        repeated = json.loads(json.dumps(first))
        repeated['meetings'].reverse()
        repeated['meetings'][1]['attendees'].reverse()

        assert meeting_prefetch._extract_json_array(
            json.dumps(first) + '\n' + json.dumps(repeated),
        ) == meetings

    @pytest.mark.parametrize('change', ['time', 'missing_meeting', 'missing_attendee',
                                       'extra_attendee', 'attendee_email', 'status',
                                       'recurrence', 'recurrence_type', 'subject', 'organizer'])
    def test_reordering_does_not_hide_content_conflicts(self, change):
        """Never merge incomplete copies or ignore meaningful field differences."""
        first = {'calendar_query_status': 'meetings_found', 'error': None, 'meetings': [
            {'subject': 'Private customer sync', 'start_time': '2026-10-28T08:00:00-05:00',
             'is_recurring': True, 'organizer_email': 'organizer@example.test',
             'attendees': [{'name': 'Private name', 'email': 'private@example.test'}]},
            {'subject': 'Second sync', 'start_time': '2026-10-28T09:00:00-05:00',
             'attendees': []},
        ]}
        repeated = json.loads(json.dumps(first))
        if change == 'time':
            repeated['meetings'][0]['start_time'] = '2026-10-28T10:00:00-05:00'
        elif change == 'missing_meeting':
            repeated['meetings'].pop()
        elif change == 'missing_attendee':
            repeated['meetings'][0]['attendees'].clear()
        elif change == 'extra_attendee':
            repeated['meetings'][0]['attendees'] *= 2
        elif change == 'attendee_email':
            repeated['meetings'][0]['attendees'][0]['email'] = 'different@example.test'
        elif change == 'recurrence':
            repeated['meetings'][0]['is_recurring'] = False
        elif change == 'recurrence_type':
            repeated['meetings'][0]['is_recurring'] = 1
        elif change == 'subject':
            repeated['meetings'][0]['subject'] = 'Different private subject'
        elif change == 'organizer':
            repeated['meetings'][0]['organizer_email'] = 'different@example.test'
        else:
            repeated['calendar_query_status'] = 'calendar_lookup_failed'
        repeated['meetings'].reverse()

        with pytest.raises(meeting_prefetch.CalendarPayloadConflictError) as caught:
            meeting_prefetch._extract_json_array(json.dumps(first) + '\n' + json.dumps(repeated))
        assert caught.value.differences
        assert len(caught.value.differences) <= meeting_prefetch.MAX_CALENDAR_DIFFERENCES
        diagnostic = json.dumps(caught.value.differences)
        assert 'private@example.test' not in diagnostic
        assert 'Private name' not in diagnostic
        assert 'Private customer sync' not in diagnostic

    @pytest.mark.parametrize('wrapper', [
        '{payload}\nSource: your calendar [1].',
        'Here are your meetings:\n{payload}\nSource: your calendar [1].',
        '```json\n{payload}\nSource: your calendar [1].\n```',
        '```json\nHere are your meetings:\n{payload}\nCalendar checked.\n```',
    ])
    @pytest.mark.parametrize('status', ['meetings_found', 'no_meetings'])
    def test_accepts_one_complete_envelope_with_surrounding_prose(self, wrapper, status):
        """Decode the complete payload without treating citations as extra JSON."""
        meetings = [{'subject': 'Customer {sync}', 'attendees': []}]
        expected = meetings if status == 'meetings_found' else []
        payload = json.dumps({
            'calendar_query_status': status, 'meetings': expected, 'error': None,
        })

        assert meeting_prefetch._extract_json_array(wrapper.format(payload=payload)) == expected

    @pytest.mark.parametrize('separator', ['\n', '\nCalendar checked.\n', '\n```\n```json\n'])
    @pytest.mark.parametrize('second_payload', [
        '{"calendar_query_status":"meetings_found",'
        '"meetings":[{"subject":"Customer sync"}],"error":null}',
        '[{"subject":"Customer sync"}]',
        '{"calendarquerystatus":"calendarlookupfailed",'
        '"meetings":[],"error":"Calendar unavailable"}',
    ])
    def test_rejects_multiple_calendar_payloads(self, separator, second_payload):
        """Never choose an empty result over a second, conflicting calendar result."""
        empty = '{"calendar_query_status":"no_meetings","meetings":[],"error":null}'

        with pytest.raises(ValueError, match='multiple calendar response payloads'):
            meeting_prefetch._extract_json_array(
                f'```json\n{empty}{separator}{second_payload}\n```',
            )

    @pytest.mark.parametrize('response', [
        '{"calendar_query_status":"no_meetings","calendarquerystatus":"meetingsfound",'
        '"meetings":[],"error":null}',
        '{"calendar_query_status":"meetings_found",'
        '"meetings":[{"subject":"First sync"}],"error":null}\n'
        '{"calendarquerystatus":"meetingsfound",'
        '"meetings":[{"subject":"Different sync"}],"error":null}',
        '{"calendar_query_status":"no_meetings","meetings":[],"error":null}\n'
        '{"calendarquerystatus":"nomeetings","meetings":',
    ])
    def test_does_not_hide_conflicts_or_truncated_repeated_payloads(self, response):
        """Only complete, semantically equivalent copies can be accepted."""
        with pytest.raises(ValueError):
            meeting_prefetch._extract_json_array(response)

    def test_does_not_recover_a_truncated_envelope_from_its_meeting_array(self):
        """A partial payload must not be mistaken for a complete calendar result."""
        with pytest.raises(ValueError, match='JSON envelope parse failed'):
            meeting_prefetch._extract_json_array(
                '{"calendar_query_status":"meetings_found",'
                '"meetings":[{"subject":"Customer sync"}],"error":'
            )

    def test_rejects_ambiguous_empty_array(self):
        with pytest.raises(
            meeting_prefetch.CalendarLookupError,
            match='ambiguous empty meeting array',
        ):
            meeting_prefetch._extract_json_array("```json\n[]\n```")

    def test_rejects_explicit_calendar_lookup_failure(self):
        with pytest.raises(
            meeting_prefetch.CalendarLookupError,
            match='calendar_lookup_failed',
        ):
            meeting_prefetch._extract_json_array(
                '```json\n'
                '{"calendar_query_status":"calendar_lookup_failed",'
                '"meetings":[],"error":"Calendar could not be read"}\n'
                '```',
            )

    def test_normalizes_collapsed_workiq_field_names(self):
        items = meeting_prefetch._extract_json_array(
            '[{"subject":"Customer sync","starttime":"2026-08-28T09:00:00-05:00",'
            '"endTime":"2026-08-28T09:30:00-05:00",'
            '"organizeremail":"seller@microsoft.com","isrecurring":false}]'
        )

        assert items[0]['start_time'] == '2026-08-28T09:00:00-05:00'
        assert items[0]['end_time'] == '2026-08-28T09:30:00-05:00'
        assert items[0]['organizer_email'] == 'seller@microsoft.com'
        assert items[0]['is_recurring'] is False


def test_empty_workiq_day_does_not_retry_or_emit_parse_failure():
    with patch(
        'app.services.workiq_service.query_workiq',
        return_value=(
            '```json\n'
            '{"calendar_query_status":"no_meetings","meetings":[],"error":null}\n'
            '```'
        ),
    ) as query_workiq, patch(
        'app.services.telemetry_shipper.queue_workiq_call',
    ) as queue_workiq_call:
        meetings, error = meeting_prefetch.fetch_workiq_meetings_for_date(
            '2026-09-20',
        )

    assert meetings == []
    assert error is None
    query_workiq.assert_called_once()
    queue_workiq_call.assert_not_called()


@pytest.mark.parametrize('status', ['partial', 'incomplete', 'calendar_lookup_failed'])
@pytest.mark.parametrize('error_detail', [None, 'Search found 14 meetings but returned only 10'])
def test_usable_incomplete_workiq_results_succeed_without_retry(status, error_detail):
    """Keep retrieved meetings even when WorkIQ cannot confirm its total."""
    available = {'subject': 'Customer sync', 'start_time': '2026-12-14T09:00:00-05:00'}
    response = json.dumps({
        'calendar_query_status': status, 'meetings': [available], 'error': error_detail,
    })
    with patch(
        'app.services.workiq_service.query_workiq', return_value=response,
    ) as query, patch(
        'app.services.workiq_service.get_meetings_for_date',
    ) as markdown_fallback:
        meetings, error = meeting_prefetch.fetch_workiq_meetings_for_date('2026-12-14')

    assert error is None
    assert meetings == [available]
    assert meeting_prefetch.is_partial_calendar(meetings)
    query.assert_called_once()
    markdown_fallback.assert_not_called()


@pytest.mark.parametrize('meetings', [[], [{}], [{'subject': 'Missing time'}]])
def test_partial_response_without_usable_meetings_is_not_a_confirmed_empty_day(meetings):
    """An incomplete list without usable records must not wipe a saved calendar."""
    with pytest.raises(meeting_prefetch.CalendarLookupError):
        meeting_prefetch._extract_json_array(json.dumps({
            'calendar_query_status': 'partial', 'meetings': meetings, 'error': None,
        }))


@pytest.mark.parametrize('offset', [-1, 0, 7])
@pytest.mark.parametrize('outlook_available', [True, False])
@pytest.mark.parametrize('outlook_meetings', [[], [{'subject': 'From Outlook'}]])
def test_outlook_is_preferred_for_every_date_with_workiq_fallback(
    offset, outlook_available, outlook_meetings,
):
    """Past, present and future dates use the same source preference."""
    target = date.today() + timedelta(days=offset)
    workiq_meetings = [{'subject': 'From WorkIQ'}]
    with patch(
        'app.services.outlook_calendar.fetch_outlook_meetings_for_date',
        return_value=outlook_meetings,
        side_effect=None if outlook_available else RuntimeError('Outlook not installed'),
    ) as outlook, patch.object(
        meeting_prefetch, 'fetch_workiq_meetings_for_date',
        return_value=(workiq_meetings, None),
    ) as workiq:
        meetings, error = meeting_prefetch.fetch_meetings_for_date(target.isoformat())

    assert error is None
    assert meetings == (outlook_meetings if outlook_available else workiq_meetings)
    outlook.assert_called_once_with(target)
    if outlook_available:
        workiq.assert_not_called()
    else:
        workiq.assert_called_once_with(target.isoformat())


def test_workiq_envelope_with_citations_does_not_need_retry_or_markdown():
    """A complete JSON object plus commentary succeeds on the original WorkIQ call."""
    response = (
        '```json\n{"calendar_query_status":"meetings_found",'
        '"meetings":[{"subject":"Customer sync"}],"error":null}\n'
        'Source: your calendar [1].\n```'
    )
    with patch(
        'app.services.workiq_service.query_workiq', return_value=response,
    ) as query_workiq, patch(
        'app.services.workiq_service.get_meetings_for_date',
    ) as markdown_fallback:
        meetings, error = meeting_prefetch.fetch_workiq_meetings_for_date('2026-10-16')

    assert meetings == [{'subject': 'Customer sync'}]
    assert error is None
    query_workiq.assert_called_once()
    markdown_fallback.assert_not_called()


def test_ambiguous_empty_workiq_day_retries_then_records_lookup_failure(calendar_retry_delay):
    """An unconfirmed empty day is retried once, never accepted as an empty calendar."""
    with patch(
        'app.services.workiq_service.query_workiq',
        return_value='```json\n[]\n```',
    ) as query_workiq, patch(
        'app.services.telemetry_shipper.queue_workiq_call',
    ) as queue_workiq_call:
        meetings, error = meeting_prefetch.fetch_workiq_meetings_for_date(
            '2026-09-20',
        )

    assert meetings is None
    assert 'ambiguous empty meeting array' in error
    assert query_workiq.call_count == 2
    calendar_retry_delay.assert_called_once_with(meeting_prefetch.WORKIQ_RETRY_DELAY_SECONDS)
    queue_workiq_call.assert_called_once_with(
        'meeting_list',
        'server_down',
        failure_type='calendar_lookup_failed',
    )


@pytest.mark.parametrize('failure', [
    RuntimeError('WorkIQ temporarily unavailable'),
    TimeoutError('WorkIQ timed out'),
    '{"calendar_query_status":"calendar_lookup_failed","meetings":[],"error":"Unavailable"}',
    '{"calendar_query_status":"meetings_found","meetings":',
])
def test_transient_workiq_failure_recovers_after_one_delayed_retry(
    failure, calendar_retry_delay, isolate_calendar_diagnostics,
):
    """Transport, calendar lookup and parsing failures share the bounded retry."""
    with patch(
        'app.services.workiq_service.query_workiq', side_effect=[failure, SAMPLE_RESPONSE],
    ) as query, patch(
        'app.services.workiq_service.get_meetings_for_date',
    ) as fallback:
        meetings, error = meeting_prefetch.fetch_workiq_meetings_for_date('2026-10-28')

    assert error is None and len(meetings) == 2
    assert query.call_count == 2
    fallback.assert_not_called()
    calendar_retry_delay.assert_called_once_with(2)
    diagnostic = json.loads(isolate_calendar_diagnostics.read_text(encoding='utf-8'))
    assert diagnostic['cat'] == 'workiq_calendar'
    assert diagnostic['date'] == '2026-10-28' and diagnostic['attempt'] == 1
    if isinstance(failure, str):
        assert diagnostic['response_chars'] == len(failure)
        assert len(diagnostic['response_sha256']) == 64
    if isinstance(failure, str) and failure.endswith(':'):
        assert diagnostic['json_error']['line'] == 1
        assert diagnostic['json_error']['column'] > 0


def test_conflicting_payload_diagnostics_are_specific_bounded_and_private(
    isolate_calendar_diagnostics,
):
    """Local logs identify changed fields, not private meeting content."""
    first = {'calendar_query_status': 'meetings_found', 'error': None, 'meetings': [
        {'subject': 'Private customer sync', 'start_time': '2026-10-28T08:00:00-05:00',
         'attendees': [{'name': 'Private name', 'email': 'private@example.test'}]},
    ]}
    repeated = json.loads(json.dumps(first))
    repeated['meetings'][0]['start_time'] = '2026-10-28T09:00:00-05:00'
    repeated['meetings'][0]['attendees'][0]['email'] = 'different@example.test'
    response = json.dumps(first) + '\n' + json.dumps(repeated)
    with patch(
        'app.services.workiq_service.query_workiq', side_effect=[response, SAMPLE_RESPONSE],
    ):
        meetings, error = meeting_prefetch.fetch_workiq_meetings_for_date('2026-10-28')

    assert error is None and meetings
    log_text = isolate_calendar_diagnostics.read_text(encoding='utf-8')
    diagnostic = json.loads(log_text)
    assert diagnostic['error_type'] == 'CalendarPayloadConflictError'
    assert diagnostic['payloads'] == [
        {'status': 'meetings_found', 'meeting_count': 1},
        {'status': 'meetings_found', 'meeting_count': 1},
    ]
    by_path = {item['path']: item for item in diagnostic['differences']}
    assert by_path['$.meetings[0].start_time']['first']['value'] == '2026-10-28T08:00:00-05:00'
    assert 'sha256' in by_path['$.meetings[0].attendees[0].email']['first']
    assert 'Private' not in log_text and '@example.test' not in log_text
    differences = meeting_prefetch._calendar_differences(
        [{'subject': 'Private'}] * 30, [{'subject': 'Changed'}] * 30,
    )
    assert len(differences) == meeting_prefetch.MAX_CALENDAR_DIFFERENCES


def test_repeated_lookup_failures_with_different_error_text_remain_lookup_failures(
    isolate_calendar_diagnostics,
):
    """Differing explanations cannot turn two failed lookups into calendar data."""
    first = {'calendar_query_status': 'calendar_lookup_failed', 'meetings': [],
             'error': 'Private lookup error one'}
    second = {**first, 'error': 'Private lookup error two'}
    response = json.dumps(first) + '\n' + json.dumps(second)
    with patch(
        'app.services.workiq_service.query_workiq', return_value=response,
    ) as query, patch(
        'app.services.workiq_service.get_meetings_for_date',
    ) as fallback, patch('app.services.telemetry_shipper.queue_workiq_call') as telemetry:
        meetings, error = meeting_prefetch.fetch_workiq_meetings_for_date('2026-10-28')

    assert meetings is None and 'calendar_lookup_failed' in error
    assert query.call_count == 2
    fallback.assert_not_called()
    telemetry.assert_called_once_with(
        'meeting_list', 'server_down', failure_type='calendar_lookup_failed',
    )
    text = isolate_calendar_diagnostics.read_text(encoding='utf-8')
    entries = [json.loads(line) for line in text.splitlines()]
    assert [entry['attempt'] for entry in entries] == [1, 2]
    assert all(entry['error_type'] == 'CalendarLookupError' for entry in entries)
    assert entries[0]['differences'][0]['path'] == '$.error'
    assert entries[0]['payloads'] == [
        {'status': 'calendar_lookup_failed', 'meeting_count': 0},
        {'status': 'calendar_lookup_failed', 'meeting_count': 0},
    ]
    assert 'Private lookup error' not in text


def test_markdown_retry_response_is_reused_and_conflicting_envelopes_cannot_be_salvaged():
    """Use a valid retry table, but never salvage prose from a conflicting envelope."""
    table = '| Time | Meeting Title | External Company |\n| 9:00 AM | Customer sync | Acme |'
    with patch(
        'app.services.workiq_service.query_workiq', side_effect=['invalid', table],
    ), patch('app.services.workiq_service.get_meetings_for_date') as fallback:
        meetings, error = meeting_prefetch.fetch_workiq_meetings_for_date('2026-10-28')
    assert error is None and meetings[0]['subject'] == 'Customer sync'
    fallback.assert_not_called()

    conflicting = (
        '{"calendar_query_status":"no_meetings","meetings":[],"error":null}\n'
        '{"calendar_query_status":"calendar_lookup_failed","meetings":[],"error":"Failed"}\n'
        + table
    )
    with patch(
        'app.services.workiq_service.query_workiq', return_value=conflicting,
    ), patch(
        'app.services.workiq_service.get_meetings_for_date',
        return_value=([{'title': 'Do not import'}], conflicting),
    ), patch('app.services.workiq_service._parse_meetings_response') as parse_table:
        meetings, error = meeting_prefetch.fetch_workiq_meetings_for_date('2026-10-28')
    assert meetings is None and 'multiple calendar response payloads' in error
    parse_table.assert_not_called()


def test_meeting_prompt_caps_attendees_and_requires_email():
    prompt = meeting_prefetch._build_prompt('2026-08-28')

    assert 'calendar_query_status' in prompt
    assert '"no_meetings" only after successfully checking' in prompt
    assert 'calendar_lookup_failed' in prompt
    assert 'no more than 15 attendees per meeting' in prompt
    assert 'choose external attendees first' in prompt
    assert 'non-null email address' in prompt


def test_missing_attendee_details_do_not_make_calendar_lookup_fail():
    """Optional attendee enrichment must not prevent importing the meeting list."""
    prompt = meeting_prefetch._build_prompt('2026-11-11')
    assert 'Missing attendee emails are not a calendar lookup failure' in prompt
    assert 'never invent or infer an email address' in prompt
    assert 'organizer_email to null when unavailable' in prompt
    assert 'return the meeting with an empty attendees array' in prompt
    response = json.dumps({
        'calendar_query_status': 'meetings_found',
        'error': None,
        'meetings': [{
            'subject': 'Customer meeting',
            'start_time': '2026-11-11T09:00:00-06:00',
            'end_time': '2026-11-11T10:00:00-06:00',
            'organizer_email': None,
            'is_recurring': False,
            'attendees': [],
        }],
    })
    with patch('app.services.workiq_service.query_workiq', return_value=response) as query:
        meetings, error = meeting_prefetch.fetch_workiq_meetings_for_date('2026-11-11')
    assert error is None
    assert len(meetings) == 1
    assert meetings[0]['attendees'] == []
    assert meetings[0]['organizer_email'] is None
    query.assert_called_once()


class TestIncludeMissingOrganizer:
    def test_adds_known_organizer_name(self, app):
        with app.app_context():
            seller = Seller(name='Jarred O\'Connor', alias='jaoconnor')
            db.session.add(seller)
            db.session.commit()

            attendees = meeting_prefetch._include_missing_organizer(
                [{'name': 'Customer', 'email': 'customer@example.com'}],
                'jaoconnor@microsoft.com',
            )

            assert attendees[-1] == {
                'name': "Jarred O'Connor",
                'email': 'jaoconnor@microsoft.com',
            }

    def test_does_not_duplicate_existing_organizer(self, app):
        with app.app_context():
            attendees = [
                {'name': 'Organizer', 'email': 'organizer@microsoft.com'},
            ]

            result = meeting_prefetch._include_missing_organizer(
                attendees, 'Organizer@Microsoft.com',
            )

            assert result == attendees

    def test_preserves_fifteen_person_limit(self, app):
        with app.app_context():
            attendees = [
                {'name': f'Person {index}', 'email': f'p{index}@example.com'}
                for index in range(15)
            ]

            result = meeting_prefetch._include_missing_organizer(
                attendees, 'organizer@microsoft.com',
            )

            assert len(result) == 15
            assert result[-1]['email'] == 'organizer@microsoft.com'


# ---------------------------------------------------------------------------
# Subject blacklist for known internal calendar noise
# ---------------------------------------------------------------------------

BLACKLIST_RESPONSE = """
```json
[
  {
    "subject": "SME&C Americas FY27 kickoff",
    "start_time": "2026-07-21T09:00:00-05:00",
    "end_time": "2026-07-21T10:00:00-05:00",
    "organizer_email": "someone@microsoft.com",
    "is_recurring": false,
    "attendees": [
      {"name": "Alex Blaine", "email": "Alex.Blaine@microsoft.com"}
    ]
  },
  {
    "subject": "Redsail - Fabric Cadence",
    "start_time": "2026-07-21T13:00:00-05:00",
    "end_time": "2026-07-21T13:30:00-05:00",
    "organizer_email": "someone@microsoft.com",
    "is_recurring": false,
    "attendees": [
      {"name": "Tammy", "email": "tammy@redsailtechnologies.com"}
    ]
  }
]
```
"""


class TestSubjectBlacklist:
    @pytest.mark.parametrize("subject", [
        "Canceled: Valeris/MSFT - Azure Sync",
        "  canceled : Customer meeting",
        "Dan K. OOO 1pm-5pm",
        "Josh OOO Texas",
        "Alex - OOF",
        "Dan Kraft out of office Aug 17th - Oct 15th",
        "MCAPS Americas community call",
        "FY27 MCAPS kickoff",
        "IMPORTANT: FY27 CAIP Landing Show",
        "FY27   CAIP Role Accelerator",
        "FY27 Partner Strategy Kick Off",
        "Briefing: FY27   Partner incentives",
        "SME&C Americas FY27 kickoff",
        "FY27 SME&C Corporate Kick Off (Option 1)",
        "Save the date: SME&C Co-Sell Connections (Internal)",
        "sme&c social",
        "SME & C leadership sync",
        "Azure Office Hours",
        "Weekly office   hours - Data & AI",
    ])
    def test_blacklisted_subjects_match(self, subject):
        assert meeting_prefetch._is_blacklisted_subject(subject) is True

    @pytest.mark.parametrize("subject", [
        "SME weekly sync",
        "SME quarterly review",
        "BOOKOOO customer review",
        "MCAPSTONE migration",
        "Backoffice Hours LLC kickoff",
        "Discussion marked Canceled: pending customer response",
        "FY27 CAIPSTONE customer planning",
        "FY27 Partnership customer planning",
        "Redsail - Fabric Cadence",
        "",
        None,
    ])
    def test_non_blacklisted_subjects_pass(self, subject):
        assert meeting_prefetch._is_blacklisted_subject(subject) is False

    def test_upsert_skips_blacklisted_meeting(self, app, redsail_customer):
        """A SME&C meeting must not be stored even though a customer named
        'SME' would otherwise match its subject."""
        with app.app_context():
            db.session.add(Customer(name="SME", tpid=920002))
            db.session.commit()

            with patch('app.services.workiq_service.query_workiq',
                       return_value=BLACKLIST_RESPONSE):
                stored, err = meeting_prefetch.prefetch_for_date('2026-07-21')

            assert err is None
            subjects = {m.subject for m in PrefetchedMeeting.query.all()}
            assert "SME&C Americas FY27 kickoff" not in subjects
            assert "Redsail - Fabric Cadence" in subjects

    def test_purge_blacklisted_removes_existing_rows(self, app, clean_prefetch_tables):
        """Rows cached before the blacklist existed get scrubbed from both
        the ghost table and the picker cache."""
        from app.models import DailyMeetingCache
        import json as _json

        with app.app_context():
            db.session.add(PrefetchedMeeting(
                workiq_id="bl-1",
                subject="SME&C Americas Social",
                start_time=datetime(2026, 7, 21, 14, 0),
                meeting_date=date(2026, 7, 21),
                expires_at=datetime(2026, 7, 28, 23, 59, 59),
            ))
            db.session.add(PrefetchedMeeting(
                workiq_id="keep-1",
                subject="Redsail - Fabric Cadence",
                start_time=datetime(2026, 7, 21, 13, 0),
                meeting_date=date(2026, 7, 21),
                expires_at=datetime(2026, 7, 28, 23, 59, 59),
            ))
            cache = DailyMeetingCache(
                meeting_date=date(2026, 7, 21),
                meetings_json=_json.dumps([
                    {"id": "bl-1", "title": "SME&C Americas Social"},
                    {"id": "keep-1", "title": "Redsail - Fabric Cadence"},
                ]),
            )
            db.session.add(cache)
            db.session.commit()

            removed = meeting_prefetch.purge_blacklisted()

            assert removed == 1
            subjects = {m.subject for m in PrefetchedMeeting.query.all()}
            assert subjects == {"Redsail - Fabric Cadence"}

            refreshed = DailyMeetingCache.query.filter_by(
                meeting_date=date(2026, 7, 21)).first()
            titles = {m['title'] for m in _json.loads(refreshed.meetings_json)}
            assert titles == {"Redsail - Fabric Cadence"}


# ---------------------------------------------------------------------------
# Datetime + organizer normalization
# ---------------------------------------------------------------------------

class TestParseDt:
    def test_parses_offset_to_utc_naive(self):
        # 13:00 -05:00 -> 18:00 UTC.
        dt = meeting_prefetch._parse_dt("2026-04-22T13:00:00-05:00")
        assert dt == datetime(2026, 4, 22, 18, 0, 0)
        assert dt.tzinfo is None

    def test_parses_timezone_less_value_as_local_wall_clock(self):
        local_value = datetime(2026, 8, 28, 9, 0, 0)
        expected_utc = (
            local_value.astimezone(timezone.utc).replace(tzinfo=None)
        )

        assert meeting_prefetch._parse_dt('2026-08-28T09:00:00') == expected_utc

    def test_returns_none_on_garbage(self):
        assert meeting_prefetch._parse_dt("not-a-date") is None
        assert meeting_prefetch._parse_dt(None) is None


class TestNormalizeOrganizer:
    def test_x500_dn_treated_as_unknown(self):
        dn = "/O=EXCHANGELABS/OU=EXCHANGE ADMINISTRATIVE GROUP/CN=ALEX"
        assert meeting_prefetch._normalize_organizer(dn) is None

    def test_lowercases_smtp(self):
        assert meeting_prefetch._normalize_organizer("Foo@Bar.com") == "foo@bar.com"


class TestSyntheticId:
    def test_stable_for_same_inputs(self):
        a = meeting_prefetch._synthetic_id("Sub", datetime(2026, 4, 22, 18), "x@y")
        b = meeting_prefetch._synthetic_id("Sub", datetime(2026, 4, 22, 18), "x@y")
        assert a == b

    def test_changes_with_time(self):
        a = meeting_prefetch._synthetic_id("Sub", datetime(2026, 4, 22, 18), "x@y")
        b = meeting_prefetch._synthetic_id("Sub", datetime(2026, 4, 22, 19), "x@y")
        assert a != b


# ---------------------------------------------------------------------------
# Customer domain matching
# ---------------------------------------------------------------------------

class TestDomainMap:
    def test_website_domain_wins(self, app, clean_prefetch_tables):
        with app.app_context():
            c = Customer(name="Acme", tpid=910002, website="https://www.acme.com/foo")
            db.session.add(c)
            db.session.commit()
            try:
                m = meeting_prefetch._build_domain_map()
                assert m.get('acme.com') == (c.id, 'website')
            finally:
                db.session.delete(c)
                db.session.commit()

    def test_contact_email_fallback(self, app, clean_prefetch_tables):
        with app.app_context():
            c = Customer(name="NoSite", tpid=910003)
            db.session.add(c)
            db.session.commit()
            db.session.add(CustomerContact(
                customer_id=c.id, name="A", email="a@nosite.io"
            ))
            db.session.commit()
            try:
                m = meeting_prefetch._build_domain_map()
                assert m.get('nosite.io') == (c.id, 'contact_email')
            finally:
                CustomerContact.query.filter_by(customer_id=c.id).delete()
                db.session.delete(c)
                db.session.commit()

    def test_internal_domain_excluded_from_contact_fallback(
        self, app, clean_prefetch_tables,
    ):
        with app.app_context():
            c = Customer(name="MS-only", tpid=910004)
            db.session.add(c)
            db.session.commit()
            db.session.add(CustomerContact(
                customer_id=c.id, name="X", email="x@microsoft.com"
            ))
            db.session.commit()
            try:
                m = meeting_prefetch._build_domain_map()
                assert 'microsoft.com' not in m
            finally:
                CustomerContact.query.filter_by(customer_id=c.id).delete()
                db.session.delete(c)
                db.session.commit()


# ---------------------------------------------------------------------------
# Full prefetch flow
# ---------------------------------------------------------------------------

class TestPrefetchForDate:
    @pytest.mark.parametrize('meetings,status', [
        ([], 'no_meetings'),
        ([{
            'subject': 'SME&C Internal planning',
            'start_time': '2026-10-23T09:00:00-05:00',
            'end_time': '2026-10-23T09:30:00-05:00',
            'organizer_email': 'seller@microsoft.com',
            'attendees': [],
        }], 'meetings_found'),
    ])
    def test_repeated_empty_or_internal_only_results_succeed_without_fallback(
        self, app, clean_prefetch_tables, meetings, status,
    ):
        """A day without customer matches is successful, not a parsing failure or retry."""
        first = {'calendar_query_status': status, 'meetings': meetings, 'error': None}
        second = {'calendarquerystatus': status.replace('_', ''),
                  'meetings': meetings, 'error': None}
        response = json.dumps(first) + '\n' + json.dumps(second)
        with app.app_context(), patch(
            'app.services.workiq_service.query_workiq', return_value=response,
        ) as query, patch(
            'app.services.workiq_service.get_meetings_for_date',
        ) as fallback:
            stored, error = meeting_prefetch.prefetch_for_date('2026-10-23')

        assert (stored, error) == (0, None)
        query.assert_called_once()
        fallback.assert_not_called()

    def test_unavailable_outlook_falls_back_to_workiq(
        self, app, clean_prefetch_tables,
    ):
        """Historical import stays seamless when guarded Outlook is unavailable."""
        with app.app_context(), patch(
            'app.services.outlook_calendar.fetch_outlook_meetings_for_date',
            side_effect=RuntimeError('No corporate Outlook calendar'),
        ), patch(
            'app.services.workiq_service.query_workiq',
            return_value=SAMPLE_RESPONSE,
        ) as workiq_query:
            stored, err = meeting_prefetch.prefetch_for_date('2026-04-22')

        assert err is None
        assert stored == 2
        workiq_query.assert_called_once()

    def test_historical_date_uses_outlook_without_workiq(
        self, app, clean_prefetch_tables,
    ):
        """Past meetings come from deterministic Outlook calendar data."""
        outlook_meetings = [{
            'subject': 'Historical Customer Sync',
            'start_time': '2026-07-06T09:00:00-05:00',
            'end_time': '2026-07-06T09:30:00-05:00',
            'organizer_email': 'seller@microsoft.com',
            'is_recurring': False,
            'attendees': [],
        }]
        with app.app_context(), patch(
            'app.services.outlook_calendar.fetch_outlook_meetings_for_date',
            return_value=outlook_meetings,
        ) as outlook_fetch, patch(
            'app.services.workiq_service.query_workiq',
        ) as workiq_query:
            stored, err = meeting_prefetch.prefetch_for_date('2026-07-06')

        assert err is None
        assert stored == 1
        outlook_fetch.assert_called_once_with(date(2026, 7, 6))
        workiq_query.assert_not_called()

    def test_markdown_fallback_stores_and_matches_meeting(
        self, app, clean_prefetch_tables,
    ):
        """Historical imports recover when WorkIQ ignores JSON format."""
        with app.app_context():
            customer = Customer(name='Calder Race Course', tpid=910099)
            db.session.add(customer)
            db.session.commit()
            legacy_meetings = [{
                'title': 'Azure SQL ESU Touchpoint',
                'start_time': datetime(2026, 7, 2, 9, 30),
                'customer': 'Calder Race Course',
            }]
            try:
                with patch(
                    'app.services.workiq_service.query_workiq',
                    return_value='I found several meetings, but cannot return JSON.',
                ), patch(
                    'app.services.workiq_service.get_meetings_for_date',
                    return_value=(legacy_meetings, '| markdown table |'),
                ) as markdown_fallback:
                    stored, err = meeting_prefetch.prefetch_for_date('2026-07-02')

                assert err is None
                assert stored == 1
                markdown_fallback.assert_called_once_with('2026-07-02')
                meeting = PrefetchedMeeting.query.filter_by(
                    subject='Azure SQL ESU Touchpoint',
                ).one()
                assert meeting.customer_id == customer.id
                assert meeting.matched_via == 'subject_name'
                assert meeting.end_time - meeting.start_time == timedelta(minutes=30)
            finally:
                PrefetchedMeetingAttendee.query.delete()
                PrefetchedMeeting.query.delete()
                db.session.delete(customer)
                db.session.commit()

    def test_inserts_meetings_and_attendees(self, app, redsail_customer):
        with app.app_context():
            with patch('app.services.workiq_service.query_workiq',
                       return_value=SAMPLE_RESPONSE):
                stored, err = meeting_prefetch.prefetch_for_date('2026-04-22')

            assert err is None
            assert stored == 2

            redsail = PrefetchedMeeting.query.filter_by(
                subject='Redsail - Fabric Cadence'
            ).first()
            assert redsail is not None
            assert redsail.customer_id == redsail_customer
            assert redsail.matched_via == 'website'
            assert redsail.is_recurring is True
            assert redsail.recurring_key is not None
            assert len(redsail.attendees) == 4
            assert any(
                attendee.email == 'martinez.reynaldo@microsoft.com'
                for attendee in redsail.attendees
            )
            externals = [a for a in redsail.attendees if a.is_external]
            assert {a.email for a in externals} == {
                'tammy.kroetch@redsailtechnologies.com',
                'joe.smith@redsailtechnologies.com',
            }

            internal = PrefetchedMeeting.query.filter_by(
                subject='INTERNAL: Mini Tab'
            ).first()
            assert internal is not None
            assert internal.customer_id is None
            assert internal.matched_via is None

    def test_idempotent_upsert_dedupes_by_workiq_id(self, app, redsail_customer):
        with app.app_context():
            with patch('app.services.workiq_service.query_workiq',
                       return_value=SAMPLE_RESPONSE):
                meeting_prefetch.prefetch_for_date('2026-04-22')
                meeting_prefetch.prefetch_for_date('2026-04-22')

            assert PrefetchedMeeting.query.count() == 2
            assert PrefetchedMeetingAttendee.query.count() == 6  # 4 + 2

    def test_future_occurrence_of_dismissed_series_stays_dismissed(
        self, app, redsail_customer,
    ):
        """A series dismissal applies when a later week is imported."""
        with app.app_context():
            recurring_key = meeting_prefetch._recurring_key(
                'Redsail - Fabric Cadence',
                'martinez.reynaldo@microsoft.com',
            )
            db.session.add(DismissedRecurringMeeting(recurring_key=recurring_key))
            db.session.commit()
            try:
                with patch(
                    'app.services.workiq_service.query_workiq',
                    return_value=SAMPLE_RESPONSE,
                ):
                    meeting_prefetch.prefetch_for_date('2026-04-22')

                meeting = PrefetchedMeeting.query.filter_by(
                    subject='Redsail - Fabric Cadence',
                ).one()
                assert meeting.dismissed is True
            finally:
                DismissedRecurringMeeting.query.filter_by(
                    recurring_key=recurring_key,
                ).delete()
                db.session.commit()

    def test_workiq_failure_returns_error(self, app, clean_prefetch_tables):
        with app.app_context():
            with patch('app.services.workiq_service.query_workiq',
                       side_effect=RuntimeError("WorkIQ down")):
                stored, err = meeting_prefetch.prefetch_for_date('2026-04-22')
            assert stored == 0
            assert err and 'WorkIQ down' in err

    @pytest.mark.parametrize('response', [
        '{"calendar_query_status":"meetings_found",'
        '"meetings":[{"subject":"Incomplete sync"}],"error":',
        '{"calendar_query_status":"no_meetings","meetings":[],"error":null}\n'
        '{"calendar_query_status":"meetings_found",'
        '"meetings":[{"subject":"Conflicting sync"}],"error":null}',
    ])
    def test_unusable_calendar_results_preserve_existing_cache(
        self, app, clean_prefetch_tables, response,
    ):
        """Neither truncated nor conflicting data can clear cached meetings or attendees."""
        with app.app_context():
            with patch(
                'app.services.workiq_service.query_workiq', return_value=SAMPLE_RESPONSE,
            ):
                stored, error = meeting_prefetch.prefetch_for_date('2026-04-22')
            assert stored == 2 and error is None
            meeting_ids = {meeting.id for meeting in PrefetchedMeeting.query.all()}
            attendee_ids = {attendee.id for attendee in PrefetchedMeetingAttendee.query.all()}

            with patch(
                'app.services.workiq_service.query_workiq', return_value=response,
            ), patch(
                'app.services.workiq_service.get_meetings_for_date', return_value=([], ''),
            ):
                stored, error = meeting_prefetch.prefetch_for_date('2026-04-22')

            assert stored == 0
            assert error and 'JSON and markdown parsing failed' in error
            assert {meeting.id for meeting in PrefetchedMeeting.query.all()} == meeting_ids
            assert {attendee.id for attendee in PrefetchedMeetingAttendee.query.all()} == attendee_ids

    def test_resync_rematches_previously_unmatched_ghost(
        self, app, clean_prefetch_tables,
    ):
        """If a customer is added between syncs, the next sync should
        retroactively map orphan ghosts that originally landed unmatched.

        Reproduces the bug observed when a fresh-install user ran the
        morning aura before completing the MSX account import: every
        ghost stored with customer_id=NULL even though attendees clearly
        matched a customer they later imported.
        """
        with app.app_context():
            # First sync: no matching customer exists for redsail.
            with patch('app.services.workiq_service.query_workiq',
                       return_value=SAMPLE_RESPONSE):
                meeting_prefetch.prefetch_for_date('2026-04-22')

            redsail = PrefetchedMeeting.query.filter_by(
                subject='Redsail - Fabric Cadence',
            ).first()
            assert redsail is not None
            assert redsail.customer_id is None

            # User now imports the customer.
            db.session.add(Customer(
                name='Redsail Technologies', tpid=910001,
                website='https://redsailtechnologies.com',
            ))
            db.session.commit()

            # Re-sync with the same WorkIQ response.
            with patch('app.services.workiq_service.query_workiq',
                       return_value=SAMPLE_RESPONSE):
                meeting_prefetch.prefetch_for_date('2026-04-22')

            redsail_after = PrefetchedMeeting.query.filter_by(
                subject='Redsail - Fabric Cadence',
            ).first()
            assert redsail_after.customer_id is not None, (
                "Re-sync should have retroactively matched the previously "
                "unmatched ghost now that the customer exists."
            )
            assert redsail_after.matched_via == 'website'


# ---------------------------------------------------------------------------
# Subject-based customer matching
# ---------------------------------------------------------------------------

class TestSubjectMatching:
    def test_phrase_is_distinctive_drops_pure_stopwords(self):
        assert meeting_prefetch._phrase_is_distinctive('Redsail') is True
        assert meeting_prefetch._phrase_is_distinctive('QS/1 Data Systems') is True
        # Pure stopwords / too-short tokens fail
        assert meeting_prefetch._phrase_is_distinctive('Inc') is False
        assert meeting_prefetch._phrase_is_distinctive('The Group') is False
        assert meeting_prefetch._phrase_is_distinctive('') is False

    def test_subject_match_via_nickname(self, app, clean_prefetch_tables):
        with app.app_context():
            c = Customer(name='QS/1 Data Systems', tpid=930001,
                         nickname='Redsail')
            db.session.add(c)
            db.session.commit()
            cid = c.id

            matchers = meeting_prefetch._build_subject_matchers()
            customer_id, via = meeting_prefetch._resolve_customer(
                attendees=[{'email': 'me@microsoft.com'}],  # only internal
                domain_map={},
                subject='Redsail - Fabric Cadence',
                subject_matchers=matchers,
            )
            assert customer_id == cid
            assert via == 'subject_nickname'

            db.session.delete(c)
            db.session.commit()

    def test_subject_match_word_bounded(self, app, clean_prefetch_tables):
        """Don't match 'redsail' inside a longer word like 'redsailing'."""
        with app.app_context():
            c = Customer(name='Redsail', tpid=930002)
            db.session.add(c)
            db.session.commit()

            matchers = meeting_prefetch._build_subject_matchers()
            customer_id, _ = meeting_prefetch._resolve_customer(
                attendees=[],
                domain_map={},
                subject='Redsailing competition recap',
                subject_matchers=matchers,
            )
            assert customer_id is None

            db.session.delete(c)
            db.session.commit()

    def test_domain_match_wins_over_subject(self, app, clean_prefetch_tables):
        """If both domain AND subject match different customers, domain wins."""
        with app.app_context():
            c1 = Customer(name='Acme Corp', tpid=930003,
                          website='https://acme.com')
            c2 = Customer(name='Redsail', tpid=930004)
            db.session.add_all([c1, c2])
            db.session.commit()
            acme_id = c1.id

            matchers = meeting_prefetch._build_subject_matchers()
            domain_map = meeting_prefetch._build_domain_map()
            customer_id, via = meeting_prefetch._resolve_customer(
                attendees=[{'email': 'x@acme.com'}],
                domain_map=domain_map,
                subject='Redsail catchup',  # subject says Redsail
                subject_matchers=matchers,
            )
            assert customer_id == acme_id  # domain wins
            assert via == 'website'

            db.session.delete(c1)
            db.session.delete(c2)
            db.session.commit()

    def test_longest_match_wins_among_subjects(self, app, clean_prefetch_tables):
        with app.app_context():
            short = Customer(name='Acme', tpid=930005)
            longer = Customer(name='Acme Industrial Holdings', tpid=930006,
                              nickname='Acme Industrial')
            db.session.add_all([short, longer])
            db.session.commit()
            longer_id = longer.id

            matchers = meeting_prefetch._build_subject_matchers()
            customer_id, _ = meeting_prefetch._resolve_customer(
                attendees=[],
                domain_map={},
                subject='Acme Industrial weekly review',
                subject_matchers=matchers,
            )
            assert customer_id == longer_id  # longer phrase wins

            db.session.delete(short)
            db.session.delete(longer)
            db.session.commit()

    # -----------------------------------------------------------------
    # First-distinctive-token fallback
    # -----------------------------------------------------------------

    def test_first_token_matches_acronym_with_legal_suffix(
        self, app, clean_prefetch_tables
    ):
        """Customer 'AWP Inc' should match meeting 'AWP & MSFT sync'
        via the first-token fallback (full name needs 'Inc')."""
        with app.app_context():
            c = Customer(name='AWP Inc', tpid=940001)
            db.session.add(c)
            db.session.commit()
            cid = c.id

            matchers = meeting_prefetch._build_subject_matchers()
            customer_id, via = meeting_prefetch._resolve_customer(
                attendees=[],
                domain_map={},
                subject='AWP & MSFT sync',
                subject_matchers=matchers,
            )
            assert customer_id == cid
            assert via == 'subject_first_token_name'

            db.session.delete(c)
            db.session.commit()

    def test_first_token_matches_name_with_corporate_suffix(
        self, app, clean_prefetch_tables
    ):
        """Customer 'Raptor Technologies, LLC' should match meeting
        'Raptor/MSFT' via first-token fallback."""
        with app.app_context():
            c = Customer(name='Raptor Technologies, LLC', tpid=940002)
            db.session.add(c)
            db.session.commit()
            cid = c.id

            matchers = meeting_prefetch._build_subject_matchers()
            customer_id, via = meeting_prefetch._resolve_customer(
                attendees=[],
                domain_map={},
                subject='Raptor/MSFT review',
                subject_matchers=matchers,
            )
            assert customer_id == cid
            assert via == 'subject_first_token_name'

            db.session.delete(c)
            db.session.commit()

    def test_first_token_skips_generic_adjective(
        self, app, clean_prefetch_tables
    ):
        """'American Widgets Inc' must NOT first-token-match every
        meeting with 'American' in the title."""
        with app.app_context():
            c = Customer(name='American Widgets Inc', tpid=940003)
            db.session.add(c)
            db.session.commit()

            matchers = meeting_prefetch._build_subject_matchers()
            customer_id, _ = meeting_prefetch._resolve_customer(
                attendees=[],
                domain_map={},
                subject='American manufacturing trends Q2',
                subject_matchers=matchers,
            )
            assert customer_id is None

            db.session.delete(c)
            db.session.commit()

    def test_first_token_skips_common_english_noun(
        self, app, clean_prefetch_tables
    ):
        """'BLOCK Communications' must NOT first-token-match meetings
        like 'Start of day calendar block'. Regression for the BLOCK
        false positive seen in production on 2026-04-23."""
        with app.app_context():
            c = Customer(name='BLOCK Communications', tpid=940010)
            db.session.add(c)
            db.session.commit()

            matchers = meeting_prefetch._build_subject_matchers()
            customer_id, _ = meeting_prefetch._resolve_customer(
                attendees=[],
                domain_map={},
                subject='Start of day calendar block',
                subject_matchers=matchers,
            )
            assert customer_id is None

            db.session.delete(c)
            db.session.commit()

    def test_first_token_skips_short_acronym_AT(
        self, app, clean_prefetch_tables
    ):
        """'AT Kearney' first-token = 'AT' (2 chars) → skipped entirely."""
        with app.app_context():
            c = Customer(name='AT Kearney', tpid=940004)
            db.session.add(c)
            db.session.commit()

            matchers = meeting_prefetch._build_subject_matchers()
            customer_id, _ = meeting_prefetch._resolve_customer(
                attendees=[],
                domain_map={},
                subject='AT review meeting',
                subject_matchers=matchers,
            )
            assert customer_id is None

            db.session.delete(c)
            db.session.commit()

    def test_first_token_ambiguous_token_dropped(
        self, app, clean_prefetch_tables
    ):
        """Two customers sharing 'Acme' as first distinctive token → neither
        gets a first-token matcher (ambiguous)."""
        with app.app_context():
            c1 = Customer(name='Acme Industrial Holdings', tpid=940005)
            c2 = Customer(name='Acme Medical Group', tpid=940006)
            db.session.add_all([c1, c2])
            db.session.commit()

            matchers = meeting_prefetch._build_subject_matchers()
            customer_id, _ = meeting_prefetch._resolve_customer(
                attendees=[],
                domain_map={},
                subject='Acme check-in',
                subject_matchers=matchers,
            )
            assert customer_id is None

            db.session.delete(c1)
            db.session.delete(c2)
            db.session.commit()

    def test_first_token_skips_leading_article(
        self, app, clean_prefetch_tables
    ):
        """'The Raptor Group' should match 'Raptor/MSFT' — leading 'The'
        is a stopword and must not count as the first token."""
        with app.app_context():
            c = Customer(name='The Raptor Group', tpid=940007)
            db.session.add(c)
            db.session.commit()
            cid = c.id

            matchers = meeting_prefetch._build_subject_matchers()
            customer_id, _ = meeting_prefetch._resolve_customer(
                attendees=[],
                domain_map={},
                subject='Raptor/MSFT review',
                subject_matchers=matchers,
            )
            assert customer_id == cid

            db.session.delete(c)
            db.session.commit()

    def test_first_token_full_name_still_wins_when_present(
        self, app, clean_prefetch_tables
    ):
        """Full-name match outranks first-token match for the same customer
        via the longest-match tiebreak."""
        with app.app_context():
            c = Customer(name='Raptor Technologies, LLC', tpid=940008)
            db.session.add(c)
            db.session.commit()
            cid = c.id

            matchers = meeting_prefetch._build_subject_matchers()
            customer_id, via = meeting_prefetch._resolve_customer(
                attendees=[],
                domain_map={},
                subject='Raptor Technologies, LLC quarterly',
                subject_matchers=matchers,
            )
            assert customer_id == cid
            assert via == 'subject_name'

            db.session.delete(c)
            db.session.commit()

    def test_first_token_skips_generic_business_noun(
        self, app, clean_prefetch_tables
    ):
        """'Corporate Office Properties Inc' must NOT first-token-match a
        meeting like 'FY27 Role Breakout | Corporate DSE - Option 1'.
        Every token in this customer's name (corporate/office/properties)
        is generic, so it should rely on domain + full-name matching only.
        Regression seen in production on 2026-07-23."""
        with app.app_context():
            c = Customer(name='CORPORATE OFFICE PROPERTIES INC',
                         tpid=940011, website='https://copt.com')
            db.session.add(c)
            db.session.commit()

            matchers = meeting_prefetch._build_subject_matchers()
            customer_id, _ = meeting_prefetch._resolve_customer(
                attendees=[],
                domain_map={},
                subject='FY27 Role Breakout | Corporate DSE - Option 1',
                subject_matchers=matchers,
            )
            assert customer_id is None

            # Domain matching still resolves it.
            domain_map = meeting_prefetch._build_domain_map()
            by_domain, _ = meeting_prefetch._resolve_customer(
                attendees=[{'email': 'leasing@copt.com', 'name': 'x'}],
                domain_map=domain_map,
                subject='FY27 Role Breakout | Corporate DSE - Option 1',
                subject_matchers=matchers,
            )
            assert by_domain == c.id

            db.session.delete(c)
            db.session.commit()

    def test_first_distinctive_token_helper(self):
        """Direct unit tests for the helper."""
        f = meeting_prefetch._first_distinctive_token
        assert f('AWP Inc') == 'AWP'
        assert f('Raptor Technologies, LLC') == 'Raptor'
        assert f('The Raptor Group') == 'Raptor'
        assert f('American Widgets') is None  # generic first token
        assert f('Apple Inc') is None
        assert f('Delta Airlines') is None
        assert f('AT Kearney') is None  # 'AT' too short
        assert f('IBM') == 'IBM'
        assert f('Inc LLC Corp') is None  # all stopwords
        assert f('Corporate Office Properties') is None  # all generic
        assert f('Properties Plus') is None  # generic first token


# ---------------------------------------------------------------------------
# Purge
# ---------------------------------------------------------------------------

class TestPurgeExpired:
    def test_drops_prior_fiscal_year_keeps_current_year(self, app, clean_prefetch_tables):
        with app.app_context():
            now = datetime.now()
            today = date.today()
            fiscal_start_year = today.year if today.month >= 7 else today.year - 1
            fiscal_start = date(fiscal_start_year, 7, 1)
            old = PrefetchedMeeting(
                workiq_id='old', subject='old',
                start_time=datetime.combine(
                    fiscal_start - timedelta(days=1), datetime.min.time(),
                ),
                meeting_date=fiscal_start - timedelta(days=1),
                expires_at=now - timedelta(days=4),
            )
            current_fy = PrefetchedMeeting(
                workiq_id='current-fy', subject='current fy',
                start_time=datetime.combine(fiscal_start, datetime.min.time()),
                meeting_date=fiscal_start,
                expires_at=now - timedelta(days=4),
            )
            today_row = PrefetchedMeeting(
                workiq_id='today', subject='today', start_time=now,
                meeting_date=today,
                expires_at=now + timedelta(days=1),
            )
            db.session.add_all([old, current_fy, today_row])
            db.session.commit()

            purged = meeting_prefetch.purge_expired()
            assert purged == 1
            remaining = {m.workiq_id for m in PrefetchedMeeting.query.all()}
            assert remaining == {'current-fy', 'today'}

    def test_keeps_meetings_inside_business_day_aura(self, app, clean_prefetch_tables):
        """Ghost-aura design: rows up to 5 business days back must survive
        ``purge_expired``, even if their stored ``expires_at`` is stale.

        Regression for the bug where ``_expires_at_for`` set expiry to
        meeting_date + 1 calendar day, so April 28/29 ghosts were nuked by
        May 1's morning prefetch despite being well inside the aura.
        """
        with app.app_context():
            now = datetime.now()
            today = date.today()
            # Build a row for each of the last 5 business days. None should
            # be purged regardless of how stale the row's expires_at is.
            kept_ids = []
            d = today
            count = 0
            while count < meeting_prefetch.GHOST_RETENTION_BUSINESS_DAYS:
                d = d - timedelta(days=1)
                if d.weekday() >= 5:
                    continue
                count += 1
                wid = f'biz-{count}'
                kept_ids.append(wid)
                db.session.add(PrefetchedMeeting(
                    workiq_id=wid,
                    subject=f'biz day -{count}',
                    start_time=datetime.combine(d, datetime.min.time()),
                    meeting_date=d,
                    # Intentionally stale: pre-fix policy would purge these.
                    expires_at=now - timedelta(days=10),
                ))
            db.session.commit()

            purged = meeting_prefetch.purge_expired()
            assert purged == 0
            remaining = {m.workiq_id for m in PrefetchedMeeting.query.all()}
            assert remaining == set(kept_ids)

    def test_expires_at_for_uses_business_days(self, app):
        """``_expires_at_for`` must skip weekends when extending retention."""
        with app.app_context():
            # Monday April 27, 2026 + 5 business days = Monday May 4, 2026.
            monday = date(2026, 4, 27)
            assert monday.weekday() == 0
            expiry = meeting_prefetch._expires_at_for(monday)
            assert expiry.date() == date(2026, 5, 4)
            assert expiry.time().hour == 23

            # Friday May 1, 2026 + 5 business days = Friday May 8, 2026.
            friday = date(2026, 5, 1)
            assert friday.weekday() == 4
            assert meeting_prefetch._expires_at_for(friday).date() == date(2026, 5, 8)


# ---------------------------------------------------------------------------
# Cache lookup
# ---------------------------------------------------------------------------

class TestGetCachedAttendees:
    def _seed(self, app):
        with app.app_context():
            m = PrefetchedMeeting(
                workiq_id='wid1',
                subject='Redsail - Fabric Cadence',
                start_time=datetime(2026, 4, 22, 18, 0, 0),
                meeting_date=date(2026, 4, 22),
                expires_at=datetime.now() + timedelta(days=1),
            )
            db.session.add(m)
            db.session.flush()
            db.session.add_all([
                PrefetchedMeetingAttendee(
                    meeting_id=m.id, name='Tammy', email='tammy@redsail.com',
                    domain='redsail.com', is_external=True,
                ),
                PrefetchedMeetingAttendee(
                    meeting_id=m.id, name='Alex', email='alex@microsoft.com',
                    domain='microsoft.com', is_external=False,
                ),
            ])
            db.session.commit()

    def test_exact_subject_match(self, app, clean_prefetch_tables):
        self._seed(app)
        with app.app_context():
            result = meeting_prefetch.get_cached_attendees(
                'Redsail - Fabric Cadence', '2026-04-22'
            )
        assert result is not None
        assert len(result) == 2
        assert all(a['title'] is None for a in result)
        emails = {a['email'] for a in result}
        assert 'tammy@redsail.com' in emails

    def test_case_and_whitespace_insensitive(self, app, clean_prefetch_tables):
        self._seed(app)
        with app.app_context():
            result = meeting_prefetch.get_cached_attendees(
                '  redsail  -  fabric  cadence  ', '2026-04-22'
            )
        assert result is not None
        assert len(result) == 2

    def test_returns_none_on_miss(self, app, clean_prefetch_tables):
        self._seed(app)
        with app.app_context():
            assert meeting_prefetch.get_cached_attendees(
                'Totally Different Meeting', '2026-04-22'
            ) is None

    def test_returns_none_on_wrong_date(self, app, clean_prefetch_tables):
        self._seed(app)
        with app.app_context():
            assert meeting_prefetch.get_cached_attendees(
                'Redsail - Fabric Cadence', '2026-04-23'
            ) is None


# ---------------------------------------------------------------------------
# Integration with attendee scrape
# ---------------------------------------------------------------------------

class TestAttendeeScrapeUsesCache:
    def test_cache_hit_skips_workiq_call(self, app, clean_prefetch_tables):
        from app.services.meeting_attendee_scrape import scrape_meeting_attendees

        with app.app_context():
            m = PrefetchedMeeting(
                workiq_id='wid1', subject='Acme Sync',
                start_time=datetime(2026, 4, 22, 14, 0, 0),
                meeting_date=date(2026, 4, 22),
                expires_at=datetime.now() + timedelta(days=1),
            )
            db.session.add(m)
            db.session.flush()
            db.session.add(PrefetchedMeetingAttendee(
                meeting_id=m.id, name='Jane Doe', email='jane@acme.com',
                domain='acme.com', is_external=True,
            ))
            db.session.commit()

            with patch('app.services.workiq_service.query_workiq') as wq:
                result = scrape_meeting_attendees(
                    'Acme Sync', '2026-04-22',
                )
            wq.assert_not_called()
            assert result['source'] == 'cache'
            assert len(result['attendees']) == 1

    def test_force_refresh_skips_cache(self, app, clean_prefetch_tables):
        from app.services.meeting_attendee_scrape import scrape_meeting_attendees

        with app.app_context():
            m = PrefetchedMeeting(
                workiq_id='wid1', subject='Acme Sync',
                start_time=datetime(2026, 4, 22, 14, 0, 0),
                meeting_date=date(2026, 4, 22),
                expires_at=datetime.now() + timedelta(days=1),
            )
            db.session.add(m)
            db.session.commit()

            fake_response = '{"attendees": [{"name": "Live", "email": "live@x.com"}]}'
            with patch('app.services.workiq_service.query_workiq',
                       return_value=fake_response) as wq:
                result = scrape_meeting_attendees(
                    'Acme Sync', '2026-04-22', force_refresh=True,
                )
            wq.assert_called_once()
            assert result['source'] == 'workiq'
