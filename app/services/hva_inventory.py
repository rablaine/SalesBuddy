"""HVA workflow and creator-based task reporting over the shared MSX task inventory."""

from datetime import date, datetime, time, timedelta, timezone
from math import ceil

from sqlalchemy import case, func, or_
from sqlalchemy.orm import Query, joinedload
from sqlalchemy.sql.elements import ColumnElement

from app.models import Customer, Milestone, MsxTask, SyncStatus
from app.services.msx_api import (
    CREATOR_INVENTORY_MARKER, HVA_TASK_CATEGORIES, TASK_CATEGORIES, build_task_url,
)

STATUS_LABELS = {0: "Open", 1: "Completed", 2: "Canceled"}
STATUS_FILTERS = {"open": 0, "completed": 1, "canceled": 2}
MAX_HISTOGRAM_BUCKETS = 10000
TASK_ACTIVITY_START = date(2026, 1, 1)
DATE_FIELDS = {
    "created": MsxTask.msx_created_on,
    "due": MsxTask.due_date,
    "completed": MsxTask.actual_end,
}


def _iso(value: datetime | None) -> str | None:
    """Serialize cached UTC dates without substituting the local import date."""
    return value.replace(tzinfo=value.tzinfo or timezone.utc).astimezone(
        timezone.utc,
    ).isoformat() if value else None


def change_hva_category(task: MsxTask, category: int) -> dict:
    """Edit a completed activity only while open, then restore its completion date."""
    from app.services.msx_api import close_task, reopen_task, update_task

    if task.statecode != 1:
        return update_task(task.msx_task_id, {"msp_taskcategory": category})

    reopened = reopen_task(task.msx_task_id)
    if not reopened.get("success"):
        return {
            "success": False,
            "error": "MSX could not reopen the completed task to change its category. "
                     + (reopened.get("error") or "The category was not changed."),
        }
    try:
        result = update_task(task.msx_task_id, {"msp_taskcategory": category})
    finally:
        restored = close_task(task.msx_task_id, actual_end=task.actual_end)
    if not restored.get("success"):
        category_result = (
            "Category saved in MSX, but the task could not be completed again."
            if result.get("success") else
            "The category change failed and the task could not be completed again. "
            + (result.get("error") or "")
        )
        return {
            "success": False, "remote_changed": True,
            "error": category_result + " The task may still be open. "
                     + (restored.get("error") or "")
                     + " Refresh MSX tasks before retrying.",
        }
    return result


def _serialize_hva(task: MsxTask) -> dict:
    """Serialize shared cached activity details for the inventory and note editor."""
    milestone = task.milestone
    customer = task.related_customer
    return {
        "id": task.id, "msx_task_id": task.msx_task_id, "subject": task.subject,
        "description": task.description, "url": build_task_url(task.msx_task_id),
        "category": task.task_category_name or "Unknown category",
        "category_code": task.task_category,
        "status": STATUS_LABELS.get(task.statecode, "Unknown"),
        "statecode": task.statecode, "created": _iso(task.msx_created_on),
        "due": _iso(task.due_date), "completed": _iso(task.actual_end),
        "customer_id": customer.id if customer else None,
        "customer": customer.name if customer else None,
        "milestone_id": milestone.id if milestone else None,
        "related": task.related_display_text or None,
    }


def get_milestone_hvas(msx_ids: list[str]) -> dict[str, list[dict]]:
    """Read all cached HVAs on selected milestones, including historical owners."""
    result = {msx_id.lower(): [] for msx_id in msx_ids}
    if not result:
        return result
    tasks = MsxTask.query.join(Milestone).filter(
        func.lower(Milestone.msx_milestone_id).in_(result),
        MsxTask.is_hva.is_(True), MsxTask.task_category.in_(HVA_TASK_CATEGORIES),
    ).options(
        joinedload(MsxTask.milestone).joinedload(Milestone.customer),
    ).order_by(MsxTask.msx_created_on.desc().nullslast(), MsxTask.id.desc()).all()
    for task in tasks:
        row = _serialize_hva(task)
        row["duration_minutes"] = task.duration_minutes
        result[task.milestone.msx_milestone_id.lower()].append(row)
    return result


def _get_inventory(
    search: str = "", status: str = "", customer_id: int | None = None,
    category: int | None = None, date_field: str = "created",
    date_from: str | None = None, date_to: str | None = None,
    sort: str = "created", direction: str = "desc", page: int = 1, per_page: int = 50,
    *, created_only: bool = False, kind: str = "", interval: str = "weekly",
) -> dict:
    """Share filtering, global sorting and pagination without mixing creator and owner scope."""
    if status not in ("", "unknown", *STATUS_FILTERS):
        raise ValueError("Choose a valid HVA status.")
    if date_field not in DATE_FIELDS:
        raise ValueError("Choose Created, Due or Completed for the date window.")
    if (isinstance(page, bool) or not isinstance(page, int) or page < 1
            or isinstance(per_page, bool) or not isinstance(per_page, int)
            or not 1 <= per_page <= 100):
        raise ValueError("Page must be positive and page size must be between 1 and 100.")
    if customer_id is not None and (
        isinstance(customer_id, bool) or not isinstance(customer_id, int) or customer_id < 1
    ):
        raise ValueError("Choose a valid customer.")
    if category is not None and (
        isinstance(category, bool) or not isinstance(category, int)
        or category not in (
            {item["value"] for item in TASK_CATEGORIES} if created_only else HVA_TASK_CATEGORIES
        )
    ):
        raise ValueError("Choose a valid task category.")
    if kind not in ("", "hva", "non-hva"):
        raise ValueError("Choose all tasks, HVAs or non-HVAs.")
    if interval not in ("daily", "weekly", "monthly"):
        raise ValueError("Choose daily, weekly or monthly activity.")
    try:
        start = date.fromisoformat(date_from) if date_from else None
        end = date.fromisoformat(date_to) if date_to else None
        end_exclusive = end + timedelta(days=1) if end else None
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Use valid YYYY-MM-DD dates for the date window.") from exc
    if start and end and start > end:
        raise ValueError("The date window must end on or after its start.")

    customer_scope = func.coalesce(MsxTask.customer_id, Milestone.customer_id)
    query = MsxTask.query.outerjoin(Milestone).outerjoin(
        Customer, Customer.id == customer_scope,
    )
    if created_only:
        query = query.filter(MsxTask.is_created_by_user.is_(True))
        if kind:
            query = query.filter(_hva_condition() if kind == "hva" else ~_hva_condition())
    else:
        query = query.filter(_hva_condition(), MsxTask.is_current_owner.is_(True))
    if customer_id is not None:
        query = query.filter(customer_scope == customer_id)
    if category is not None:
        query = query.filter(MsxTask.task_category == category)
    if status == "unknown":
        query = query.filter(or_(MsxTask.statecode.is_(None), MsxTask.statecode.notin_([0, 1, 2])))
    elif status:
        query = query.filter(MsxTask.statecode == STATUS_FILTERS[status])
    search = search.strip()
    if search:
        pattern = f"%{search}%"
        query = query.filter(or_(
            MsxTask.subject.ilike(pattern), MsxTask.description.ilike(pattern),
            MsxTask.task_category_name.ilike(pattern), Customer.name.ilike(pattern),
            Milestone.title.ilike(pattern), Milestone.milestone_number.ilike(pattern),
            MsxTask.msx_regarding_name.ilike(pattern),
        ))
    if start:
        query = query.filter(DATE_FIELDS[date_field] >= datetime.combine(start, time.min))
    if end_exclusive:
        query = query.filter(DATE_FIELDS[date_field] < datetime.combine(end_exclusive, time.min))

    status_expression = case(
        *[(MsxTask.statecode == code, label) for code, label in STATUS_LABELS.items()],
        else_="Unknown",
    )
    sort_columns = {
        **DATE_FIELDS, "subject": func.lower(MsxTask.subject),
        "status": status_expression, "category": func.lower(MsxTask.task_category_name),
        "customer": func.lower(Customer.name),
        "related": func.lower(case(
            (Milestone.id.isnot(None), func.coalesce(
                func.nullif(Milestone.title, ""), func.nullif(Milestone.milestone_number, ""),
                "View in MSX",
            )),
            (Customer.id.isnot(None), "Account: " + Customer.name),
            else_=func.nullif(MsxTask.msx_regarding_name, ""),
        )),
    }
    if created_only:
        sort_columns["kind"] = case((_hva_condition(), "HVA"), else_="Non-HVA")
    if sort not in sort_columns or direction not in ("asc", "desc"):
        raise ValueError("Choose a valid sort column and direction.")
    counts = dict(query.with_entities(MsxTask.statecode, func.count(MsxTask.id))
                  .group_by(MsxTask.statecode).all())
    summary = {label.lower(): counts.get(code, 0) for code, label in STATUS_LABELS.items()}
    summary["unknown"] = sum(count for code, count in counts.items() if code not in STATUS_LABELS)
    summary["total"] = sum(counts.values())
    histogram = []
    if created_only:
        summary["hva"] = query.filter(_hva_condition()).count()
        summary["non_hva"] = summary["total"] - summary["hva"]
        summary["undated"] = query.filter(MsxTask.msx_created_on.is_(None)).count()
        histogram = _creation_histogram(query, interval, start, end)
    pages = max(1, ceil(summary["total"] / per_page))
    page = min(page, pages)
    column = sort_columns[sort]
    ordered = column.asc() if direction == "asc" else column.desc()
    tasks = query.options(
        joinedload(MsxTask.milestone).joinedload(Milestone.customer),
        joinedload(MsxTask.customer),
    ).order_by(ordered.nullslast(), MsxTask.id.desc()).offset((page - 1) * per_page).limit(
        per_page,
    ).all()
    rows = [_serialize_hva(task) for task in tasks]
    if created_only:
        for row, task in zip(rows, tasks):
            row["is_hva"] = task.is_hva and task.task_category in HVA_TASK_CATEGORIES
            row["kind"] = "HVA" if row["is_hva"] else "Non-HVA"
    source = SyncStatus.get_status("owned_tasks")
    result = {
        "rows": rows, "summary": summary, "page": page, "pages": pages, "per_page": per_page,
        "complete_inventory": source["state"] == "complete",
        "last_synced": _iso(source["completed_at"]),
    }
    if created_only:
        result.update(
            histogram=histogram, interval=interval, timezone="UTC", week_start="Sunday",
            complete_inventory=(source["state"] == "complete"
                                and source["details"] == CREATOR_INVENTORY_MARKER),
        )
    return result


def _hva_condition() -> ColumnElement[bool]:
    """Use the same canonical HVA classification for rows, counts and chart segments."""
    return MsxTask.is_hva.is_(True) & MsxTask.task_category.in_(HVA_TASK_CATEGORIES)


def _bucket_start(day: date, interval: str) -> date:
    """Group UTC creation dates into Sunday weeks, with a partial opening week in 2026."""
    if interval == "monthly":
        return day.replace(day=1)
    if interval == "weekly":
        try:
            return max(
                TASK_ACTIVITY_START, day - timedelta(days=(day.weekday() + 1) % 7),
            )
        except OverflowError as exc:
            raise ValueError("The first reporting week is outside the supported date range.") from exc
    return day


def _creation_histogram(
    query: Query[MsxTask], interval: str, start: date | None, end: date | None,
) -> list[dict]:
    """Chart matching creations from 2026 onward, without restricting the task list."""
    start = max(start or TASK_ACTIVITY_START, TASK_ACTIVITY_START)
    created_day = func.date(MsxTask.msx_created_on)
    daily = query.with_entities(
        created_day, func.count(MsxTask.id),
        func.sum(case((_hva_condition(), 1), else_=0)),
    ).filter(
        MsxTask.msx_created_on >= datetime.combine(start, time.min),
    ).group_by(created_day).all()
    if not daily:
        return []
    buckets: dict[date, list[int]] = {}
    for day, total, hva in daily:
        key = _bucket_start(date.fromisoformat(day), interval)
        values = buckets.setdefault(key, [0, 0])
        values[0] += total
        values[1] += hva
    current = _bucket_start(start, interval)
    last = _bucket_start(end, interval) if end else max(buckets)
    result = []
    while True:
        if len(result) >= MAX_HISTOGRAM_BUCKETS:
            raise ValueError("Choose a shorter date window or a coarser activity interval.")
        total, hva = buckets.get(current, [0, 0])
        hva_percent = round(100 * hva / total, 1) if total else 0
        result.append({
            "start": current.isoformat(), "total": total, "hva": hva, "non_hva": total - hva,
            "hva_percent": hva_percent,
            "non_hva_percent": round(100 - hva_percent, 1) if total else 0,
        })
        if current == last:
            return result
        if interval == "monthly":
            current = (
                current.replace(year=current.year + 1, month=1) if current.month == 12
                else current.replace(month=current.month + 1)
            )
        elif interval == "weekly":
            current = _bucket_start(current + timedelta(days=7), interval)
        else:
            current += timedelta(days=1)


def get_hva_inventory(
    search: str = "", status: str = "", customer_id: int | None = None,
    category: int | None = None, date_field: str = "created",
    date_from: str | None = None, date_to: str | None = None,
    sort: str = "created", direction: str = "desc", page: int = 1, per_page: int = 50,
) -> dict:
    """Preserve the owned-HVA workflow and its existing filter contract."""
    return _get_inventory(
        search, status, customer_id, category, date_field, date_from, date_to,
        sort, direction, page, per_page,
    )


def get_task_inventory(
    search: str = "", status: str = "", customer_id: int | None = None,
    category: int | None = None, date_from: str | None = None, date_to: str | None = None,
    sort: str = "created", direction: str = "desc", page: int = 1, per_page: int = 50,
    kind: str = "", interval: str = "weekly",
) -> dict:
    """Report tasks created by this user, across owners, statuses and HVA classifications."""
    return _get_inventory(
        search, status, customer_id, category, "created", date_from, date_to,
        sort, direction, page, per_page, created_only=True, kind=kind, interval=interval,
    )
