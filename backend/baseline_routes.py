from access_service import begin_transaction
"""Review and explicitly accept immutable project schedule versions."""
from datetime import date, datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, defer

from baseline_service import build_candidate, compare_snapshot, digest_of
from database import get_db
from models import Project, ProjectScheduleBaseline, ProjectBaselineProgressObservation
from cell_service import CellProgress
from progress_curve_service import curve_response, progress_inputs
from network_service import load_network
from variance_service import cellular_variance

router = APIRouter(prefix="/api/projects/{project_id}/schedule-baselines")
Source = Literal["recorded", "network"]


class BaselineAccept(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    source: Source
    title: str = Field(min_length=1, max_length=200)
    reason: str = Field(min_length=1, max_length=2000)
    expected_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    expected_latest_version: int = Field(ge=0, strict=True)


def require_project(db, project_id):
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Project not found")
    return project


def latest_version(db, project_id):
    return db.query(func.max(ProjectScheduleBaseline.version)).filter_by(
        project_id=project_id,
    ).scalar() or 0


def header(row):
    return {
        "version": row.version, "title": row.title, "reason": row.reason,
        "source": row.source, "accepted_at": row.accepted_at.isoformat() + "Z",
        "digest": row.digest, "activity_count": row.activity_count,
        "planned_start": row.planned_start, "planned_finish": row.planned_finish,
    }


def begin(db, write=False):
    # SQLite's legacy transaction mode does not start a DB read transaction
    # on SELECT. Explicitly hold a coherent snapshot; serialize acceptance
    # with schedule edits and other version creation before any reads.
    begin_transaction(db, write)


@router.get("")
def list_baselines(project_id: int, db: Session = Depends(get_db)):
    require_project(db, project_id)
    rows = db.query(ProjectScheduleBaseline).options(defer(ProjectScheduleBaseline.snapshot)).filter_by(
        project_id=project_id,
    ).order_by(ProjectScheduleBaseline.version.desc()).all()
    return [header(row) for row in rows]


@router.get("/preview")
def preview_baseline(project_id: int, source: Source = Query("recorded"), db: Session = Depends(get_db)):
    begin(db)
    project = require_project(db, project_id)
    tasks, links = load_network(db, project_id)
    snapshot, issues, warnings = build_candidate(project, tasks, links, source)
    return {
        "status": "ready" if snapshot is not None else "blocked",
        "snapshot": snapshot, "issues": issues, "warnings": warnings,
        "digest": digest_of(snapshot) if snapshot is not None else None,
        "latest_version": latest_version(db, project_id),
        "task_names": {task.id: f"{task.code} · {task.name}" for task in tasks},
        "dependencies": [
            {"id": link.id, "predecessor_task_id": link.predecessor_task_id,
             "successor_task_id": link.successor_task_id}
            for link in links
        ],
    }


@router.post("", status_code=201)
def accept_baseline(project_id: int, payload: BaselineAccept, db: Session = Depends(get_db)):
    try:
        begin(db, write=True)
        project = require_project(db, project_id)
        prior_version = latest_version(db, project_id)
        if prior_version != payload.expected_latest_version:
            raise HTTPException(409, "Baseline versions changed. Review a new preview.")
        tasks, links = load_network(db, project_id)
        snapshot, _, _ = build_candidate(project, tasks, links, payload.source)
        if snapshot is None or digest_of(snapshot) != payload.expected_digest:
            raise HTTPException(409, "Schedule changed or is no longer valid. Review a new preview.")
        if prior_version:
            previous_digest = db.query(ProjectScheduleBaseline.digest).filter_by(
                project_id=project_id, version=prior_version,
            ).scalar()
            if previous_digest == payload.expected_digest:
                raise HTTPException(409, "This schedule is already the latest accepted baseline.")
        row = ProjectScheduleBaseline(
            project_id=project_id, version=prior_version + 1,
            title=payload.title, reason=payload.reason, source=payload.source,
            accepted_at=datetime.now(timezone.utc).replace(tzinfo=None),
            digest=payload.expected_digest, activity_count=len(snapshot["activities"]),
            planned_start=date.fromisoformat(snapshot["planned_start"]),
            planned_finish=date.fromisoformat(snapshot["planned_finish"]),
            snapshot=snapshot,
        )
        db.add(row)
        db.flush()
        result = header(row)
        db.commit()
        return result
    except HTTPException:
        db.rollback()
        raise
    except (IntegrityError, OperationalError) as exc:
        db.rollback()
        raise HTTPException(409, "Baseline could not be accepted. Review again and retry.") from exc


@router.get("/{version}")
def get_baseline(project_id: int, version: int, db: Session = Depends(get_db)):
    begin(db)
    project = require_project(db, project_id)
    row = db.query(ProjectScheduleBaseline).filter_by(project_id=project_id, version=version).first()
    if row is None:
        raise HTTPException(404, "Schedule baseline not found")
    if row.digest != digest_of(row.snapshot):
        raise HTTPException(409, "Baseline integrity check failed.")
    tasks, _ = load_network(db, project_id)
    return {
        **header(row), "snapshot": row.snapshot,
        "reference_changed": project.start_date is None or project.start_date.isoformat() != row.snapshot["reference_date"],
        "comparison": compare_snapshot(row.snapshot, tasks),
    }


# =========================================
# Time-phased planned and captured actual physical progress
# =========================================

class ProgressObservationAccept(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    expected_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    note: str = Field(min_length=1, max_length=2000)


def require_baseline(db, project_id, version):
    require_project(db, project_id)
    row = db.query(ProjectScheduleBaseline).filter_by(project_id=project_id, version=version).first()
    if row is None:
        raise HTTPException(404, "Schedule baseline not found")
    if row.digest != digest_of(row.snapshot):
        raise HTTPException(409, "Baseline integrity check failed.")
    return row


@router.get("/{version}/progress-curve")
def get_progress_curve(project_id: int, version: int, db: Session = Depends(get_db)):
    begin(db)
    baseline = require_baseline(db, project_id, version)
    cells = CellProgress(db, project_id)
    observations = db.query(ProjectBaselineProgressObservation).options(
        defer(ProjectBaselineProgressObservation.snapshot),
    ).filter_by(baseline_id=baseline.id).order_by(
        ProjectBaselineProgressObservation.observed_at, ProjectBaselineProgressObservation.id,
    ).all()
    return curve_response(baseline, cells, datetime.now(timezone.utc).date(), observations)


@router.get("/{version}/cellular-variance")
def get_cellular_variance(project_id: int, version: int, db: Session = Depends(get_db)):
    """Read-only decomposition on the same frozen basis as the progress curve."""
    begin(db)
    baseline = require_baseline(db, project_id, version)
    return cellular_variance(baseline, CellProgress(db, project_id), datetime.now(timezone.utc).date())


@router.post("/{version}/progress-observations", status_code=201)
def record_progress_observation(project_id: int, version: int, payload: ProgressObservationAccept,
                                db: Session = Depends(get_db)):
    try:
        begin(db, write=True)
        baseline = require_baseline(db, project_id, version)
        now = datetime.now(timezone.utc)
        cells = CellProgress(db, project_id)
        actual = progress_inputs(baseline, cells, now.date())[4]
        previous = db.query(ProjectBaselineProgressObservation).filter_by(
            baseline_id=baseline.id,
        ).order_by(ProjectBaselineProgressObservation.observed_at.desc(),
                   ProjectBaselineProgressObservation.id.desc()).first()
        if actual is not None:
            actual["previous_observation_id"] = previous.id if previous else None
        if actual is None or digest_of(actual) != payload.expected_digest:
            raise HTTPException(409, "Progress, scope or observation date changed. Refresh and review again.")
        # Allow a same-day correction/reversal, but reject unchanged consecutive
        # observations. The prior ID makes a concurrently reviewed request stale.
        if previous and {k: v for k, v in previous.snapshot.items() if k != "previous_observation_id"} == {
            k: v for k, v in actual.items() if k != "previous_observation_id"
        }:
            raise HTTPException(409, "Unchanged progress already recorded today.")
        row = ProjectBaselineProgressObservation(
            baseline_id=baseline.id, observed_at=now.replace(tzinfo=None), observed_on=now.date(),
            actual_progress=actual["actual_progress"], note=payload.note,
            digest=payload.expected_digest, snapshot=actual,
        )
        db.add(row)
        db.flush()
        result = {"id": row.id, "progress": row.actual_progress, "observed_at": now.isoformat()}
        db.commit()
        return result
    except HTTPException:
        db.rollback()
        raise
    except (IntegrityError, OperationalError) as exc:
        db.rollback()
        raise HTTPException(409, "Observation already recorded or could not be saved. Refresh and review again.") from exc


@router.get("/{version}/progress-observations/{observation_id}")
def get_progress_observation(project_id: int, version: int, observation_id: int, db: Session = Depends(get_db)):
    begin(db)
    baseline = require_baseline(db, project_id, version)
    row = db.query(ProjectBaselineProgressObservation).filter_by(
        baseline_id=baseline.id, id=observation_id,
    ).first()
    if row is None:
        raise HTTPException(404, "Progress observation not found")
    if row.digest != digest_of(row.snapshot) or row.snapshot["actual_progress"] != row.actual_progress:
        raise HTTPException(409, "Observation integrity check failed.")
    return {"id": row.id, "observed_at": row.observed_at.isoformat() + "Z", "note": row.note, "snapshot": row.snapshot}
