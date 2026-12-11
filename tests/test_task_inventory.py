"""Creator-based task rows and full-scope UTC creation activity."""

from datetime import datetime

import pytest
from bs4 import BeautifulSoup

from app.models import Customer, Job, MsxTask, SyncStatus, db
from app.services.hva_inventory import get_hva_inventory, get_task_inventory
from app.services.msx_api import CREATOR_INVENTORY_MARKER, TASK_CATEGORIES
from app.services.salesiq_tools import execute_tool


@pytest.fixture
def created_tasks(client):
    """Mix creation dates, completion states, classifications and ownership."""
    hva = next(item for item in TASK_CATEGORIES if item["is_hva"])
    non_hva = next(item for item in TASK_CATEGORIES if not item["is_hva"])
    customer = Customer(name="Task report customer", tpid=983712)
    db.session.add(customer)
    db.session.flush()
    rows = []
    for name, created, state, is_hva, owned in (
        ("Saturday HVA", datetime(2026, 10, 31, 23, 59, 59), 1, True, False),
        ("Sunday task", datetime(2026, 11, 1), 0, False, True),
        ("Sunday HVA", datetime(2026, 11, 1, 23, 59, 59), 0, True, True),
        ("Tuesday task", datetime(2026, 11, 3, 12), 1, False, True),
        ("Undated task", None, 2, False, True),
    ):
        category = hva if is_hva else non_hva
        row = MsxTask(
            msx_task_id=name, subject=name, msx_created_on=created, statecode=state,
            task_category=category["value"], task_category_name=category["label"],
            is_hva=is_hva, is_created_by_user=True, is_current_owner=owned,
            customer_id=customer.id if is_hva else None,
            due_date=datetime(2026, 9, 1),
            actual_end=datetime(2026, 12, 1) if state == 1 else None,
        )
        db.session.add(row)
        rows.append(row)
    db.session.add(MsxTask(
        msx_task_id="created-by-others", subject="Someone else's work",
        task_category=hva["value"], is_hva=True, is_current_owner=True,
        is_created_by_user=False, msx_created_on=datetime(2026, 11, 4),
    ))
    db.session.commit()
    return {"rows": rows, "customer": customer, "hva": hva, "non_hva": non_hva}


def test_created_scope_includes_all_states_and_reassigned_work_without_inventing_dates(
    created_tasks,
):
    """Manager totals concern the creator, not the current owner or completion date."""
    data = get_task_inventory(per_page=1)
    assert data["summary"] == {
        "total": 5, "hva": 2, "non_hva": 3, "open": 2, "completed": 2,
        "canceled": 1, "unknown": 0, "undated": 1,
    }
    assert data["pages"] == 5
    assert data["rows"][0]["subject"] == "Tuesday task"
    assert get_task_inventory()["rows"][-1]["created"] is None
    assert sum(bucket["total"] for bucket in data["histogram"]) == 4
    assert any(row["subject"] == "Saturday HVA" for row in get_task_inventory()["rows"])
    assert all(row["subject"] != "Saturday HVA" for row in get_hva_inventory()["rows"])
    assert data["complete_inventory"] is False
    SyncStatus.mark_completed("owned_tasks", success=True)
    assert get_task_inventory()["complete_inventory"] is False
    SyncStatus.mark_completed("owned_tasks", success=True, details=CREATOR_INVENTORY_MARKER)
    assert get_task_inventory()["complete_inventory"] is True


@pytest.mark.parametrize("interval, starts, totals, hvas", [
    ("daily", ["2026-10-31", "2026-11-01", "2026-11-02", "2026-11-03"],
     [1, 2, 0, 1], [1, 1, 0, 0]),
    ("weekly", ["2026-10-25", "2026-11-01"], [1, 3], [1, 1]),
    ("monthly", ["2026-10-01", "2026-11-01"], [1, 3], [1, 1]),
])
def test_histogram_uses_created_utc_dates_sunday_weeks_and_all_pages(
    created_tasks, interval, starts, totals, hvas,
):
    """Stacks add to the actual volume, including zero gaps, rather than a 100% height."""
    data = get_task_inventory(interval=interval, per_page=1, date_from="2026-10-31")
    buckets = data["histogram"]
    assert [bucket["start"] for bucket in buckets] == starts
    assert [bucket["total"] for bucket in buckets] == totals
    assert [bucket["hva"] for bucket in buckets] == hvas
    for bucket in buckets:
        assert bucket["hva"] + bucket["non_hva"] == bucket["total"]
        assert bucket["hva_percent"] + bucket["non_hva_percent"] == (
            100 if bucket["total"] else 0
        )
    assert data["timezone"] == "UTC"
    assert data["week_start"] == "Sunday"


def test_creation_filters_and_classification_control_table_counts_and_chart_together(created_tasks):
    """Inclusive UTC boundaries must agree for every report representation."""
    data = get_task_inventory(date_from="2026-11-01", date_to="2026-11-01", interval="daily")
    assert data["summary"]["total"] == 2
    assert data["histogram"] == [{
        "start": "2026-11-01", "total": 2, "hva": 1, "non_hva": 1,
        "hva_percent": 50.0, "non_hva_percent": 50.0,
    }]
    assert get_task_inventory(kind="hva")["summary"]["total"] == 2
    assert get_task_inventory(kind="non-hva")["summary"]["total"] == 3
    assert get_task_inventory(status="completed")["summary"]["total"] == 2
    assert get_task_inventory(customer_id=created_tasks["customer"].id)["summary"]["total"] == 2
    assert get_task_inventory(category=created_tasks["non_hva"]["value"])["summary"]["total"] == 3
    assert get_task_inventory(search="Saturday")["summary"]["total"] == 1
    window = get_task_inventory(
        date_from="2026-10-30", date_to="2026-11-04", interval="daily",
    )["histogram"]
    assert [bucket["total"] for bucket in window] == [0, 1, 2, 0, 1, 0]


def test_unclassified_created_task_remains_in_non_hva_counts_and_filter(created_tasks):
    """Unrecognized legacy classification must not disappear from either chart segment."""
    db.session.add(MsxTask(
        msx_task_id="unclassified", subject="Unclassified activity",
        is_hva=True, task_category=0, is_created_by_user=True,
        msx_created_on=datetime(2026, 11, 3),
    ))
    db.session.commit()
    data = get_task_inventory(kind="non-hva", search="Unclassified", interval="daily")
    assert data["summary"]["total"] == 1
    assert data["rows"][0]["kind"] == "Non-HVA"
    assert sum(bucket["non_hva"] for bucket in data["histogram"]) == 1
    assert sum(bucket["hva"] for bucket in data["histogram"]) == 0


@pytest.mark.parametrize("query", [
    "date_to=9999-12-30",
    "date_to=9999-12-31",
])
def test_extreme_reporting_dates_fail_cleanly(client, created_tasks, query):
    """Out-of-range weeks and impractically large charts produce useful validation errors."""
    response = client.get("/api/reports/tasks?" + query)
    assert response.status_code == 400
    assert response.json["success"] is False
    assert response.json["error"]


@pytest.mark.parametrize("interval, active_periods", [
    ("daily", {"2026-01-01": 1, "2026-01-03": 1, "2026-01-04": 1, "2026-02-01": 1}),
    ("weekly", {"2026-01-01": 2, "2026-01-04": 1, "2026-02-01": 1}),
    ("monthly", {"2026-01-01": 3, "2026-02-01": 1}),
])
def test_chart_starts_in_2026_without_losing_older_table_rows(
    created_tasks, interval, active_periods,
):
    """Exclude pre-2026 creations and keep the first partial week out of 2025."""
    for index, created in enumerate((
        datetime(2025, 12, 31, 23, 59, 59), datetime(2026, 1, 1),
        datetime(2026, 1, 3, 23, 59, 59), datetime(2026, 1, 4), datetime(2026, 2, 1),
    )):
        category = created_tasks["hva"] if index in (1, 3) else created_tasks["non_hva"]
        db.session.add(MsxTask(
            msx_task_id=f"boundary-{index}", subject=f"Boundary {index}",
            is_hva=category["is_hva"], task_category=category["value"],
            is_created_by_user=True, msx_created_on=created,
        ))
    db.session.commit()
    data = get_task_inventory(search="Boundary", interval=interval, per_page=1)
    assert data["summary"]["total"] == 5
    assert data["histogram"][0]["start"] == "2026-01-01"
    assert {bucket["start"]: bucket["total"] for bucket in data["histogram"]
            if bucket["total"]} == active_periods
    assert sum(bucket["hva"] for bucket in data["histogram"]) == 2
    assert sum(bucket["non_hva"] for bucket in data["histogram"]) == 2
    old = get_task_inventory(search="Boundary", interval=interval, date_to="2025-12-31")
    assert old["summary"]["total"] == 1
    assert old["rows"][0]["created"].startswith("2025-12-31")
    assert old["histogram"] == []


@pytest.mark.parametrize("interval", ["daily", "weekly"])
def test_earlier_date_filter_cannot_move_chart_before_2026(created_tasks, interval):
    """The chart cutoff is independent of the task table's date window."""
    data = get_task_inventory(date_from="0001-01-01", interval=interval)
    assert data["histogram"][0]["start"] == "2026-01-01"
    assert data["summary"]["total"] == 4


@pytest.mark.parametrize("sort", [
    "created", "subject", "kind", "status", "category", "customer", "related", "due", "completed",
])
@pytest.mark.parametrize("direction", ["asc", "desc"])
def test_task_sorting_is_global_with_unknown_values_last(
    created_tasks, sort, direction,
):
    """Sorting must cover the whole inventory, not merely the currently visible page."""
    rows = get_task_inventory(sort=sort, direction=direction)["rows"]
    tied = sorted(rows, key=lambda row: row["id"], reverse=True)
    expected = sorted(
        (row for row in tied if row[sort] is not None),
        key=lambda row: row[sort].lower(), reverse=direction == "desc",
    ) + [row for row in tied if row[sort] is None]
    assert [row["id"] for row in rows] == [row["id"] for row in expected]
    paged = [
        get_task_inventory(sort=sort, direction=direction, per_page=1, page=page)["rows"][0]["id"]
        for page in range(1, 6)
    ]
    assert paged == [row["id"] for row in expected]


@pytest.mark.parametrize("query", [
    "interval=quarterly", "kind=bogus", "date_from=bad", "date_from=2026-12-02&date_to=2026-12-01",
    "sort=bad", "direction=bad", "page=0", "per_page=101", "category=123", "customer_id=-1",
])
def test_invalid_report_options_fail_explicitly_without_launching_work(client, query):
    """Invalid filters must not silently broaden manager-facing counts."""
    response = client.get("/api/reports/tasks?" + query)
    assert response.status_code == 400
    assert response.json["success"] is False
    assert response.json["error"]
    assert Job.query.count() == 0


def test_tasks_tab_api_and_salesiq_share_the_same_counts_without_changing_hva_workflow(
    client, created_tasks,
):
    """Two separate tabs retain their own scopes, controls, global sort and paging state."""
    options = {"interval": "monthly", "per_page": 1}
    api = client.get("/api/reports/tasks?interval=monthly&per_page=1").json
    tool = execute_tool("report_tasks", options)
    assert api["rows"] == tool["rows"]
    assert api["summary"] == tool["summary"]
    assert api["histogram"] == tool["histogram"]
    response = client.get("/reports/hvas?tab=tasks&interval=monthly&per_page=1")
    assert response.status_code == 200
    soup = BeautifulSoup(response.data, "html.parser")
    assert soup.h1.get_text() == "HVAs and Tasks"
    assert soup.select_one('.hva-tabs a[aria-current="page"]')["href"].endswith("tab=tasks")
    assert soup.select_one("#hvaTable")["data-sb-sort-default-column"] == "0"
    assert soup.select_one("#hvaTable")["data-sb-sort-default-direction"] == "descending"
    assert len(soup.select("#hvaTable tbody tr")) == 1
    created = soup.select_one("#hvaTable tbody td time")
    assert created.get_text(strip=True) == api["rows"][0]["created"][:10]
    assert not created.has_attr("title")
    assert len(soup.select("#hvaTable th[data-hva-sort]")) == 8
    assert len(soup.select("#hvaTable tbody tr td")) == 8
    assert not soup.select('#hvaTable th[data-hva-sort="completed"]')
    assert soup.select_one("#hvaTable tbody .hva-state").get_text(strip=True) == (
        api["rows"][0]["status"]
    )
    assert soup.select_one("#taskInterval option[selected]")["value"] == "monthly"
    assert soup.select_one("#taskInterval")["form"] == "hvaFilters"
    assert soup.select_one("#taskActivityChart")
    assert not soup.select("[data-hva-action]")
    assert soup.select_one('[data-sb-sync-progress="activity-reconciliation"]')
    assert "tab=tasks" in soup.select_one('a[rel="next"]')["href"]
    original = BeautifulSoup(client.get("/reports/hvas").data, "html.parser")
    assert original.select("[data-hva-action]")
    assert original.select_one("#hvaDateField")
    assert not original.select("#taskActivityChart")
    assert Job.query.count() == 0


def test_task_report_can_open_a_completion_sorted_api_link_without_a_completion_column(
    client, created_tasks,
):
    """A read-tool link may sort by a field that is not displayed in the table."""
    response = client.get("/reports/hvas?tab=tasks&sort=completed")
    assert response.status_code == 200
    soup = BeautifulSoup(response.data, "html.parser")
    table = soup.select_one("#hvaTable")
    assert not table.has_attr("data-sb-sort-default-column")
    assert not table.has_attr("data-sb-sort-default-direction")
    assert len(table.select("thead th")) == 8
    assert all(len(row.select("td")) == 8 for row in table.select("tbody tr"))
