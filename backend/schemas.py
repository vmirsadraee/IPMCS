from datetime import date, datetime
from pydantic import BaseModel, ConfigDict, Field


# =========================================
# Project
# =========================================

class ProjectCreate(BaseModel):
    code: str
    name: str
    description: str | None = None
    status: str = "planning"
    start_date: date | None = None


class ProjectResponse(BaseModel):
    access_level: str | None = None
    id: int
    code: str
    name: str
    description: str | None = None
    status: str
    start_date: date | None = None

    class Config:
        from_attributes = True


# =========================================
# Task
# =========================================

class TaskCreate(BaseModel):
    project_id: int
    parent_task_id: int | None = None

    code: str
    name: str
    description: str | None = None

    status: str = "not_started"
    execution_state: str = "not_evaluated"
    priority: str = "medium"
    progress_type: str = "manual"
    include_in_progress: bool = True

    duration: int | None = Field(default=None, ge=1)
    planned_start: date | None = None
    planned_finish: date | None = None

    actual_start: date | None = None
    actual_finish: date | None = None

    progress: int = Field(
        default=0,
        ge=0,
        le=100,
    )

    weight: float = Field(
        default=100,
        ge=0,
        le=100,
    )

    notes: str | None = None


class TaskUpdate(BaseModel):
    parent_task_id: int | None = None

    code: str | None = None
    name: str | None = None
    description: str | None = None

    status: str | None = None
    execution_state: str | None = None
    priority: str | None = None
    progress_type: str | None = None
    include_in_progress: bool | None = None

    duration: int | None = Field(default=None, ge=1)
    planned_start: date | None = None
    planned_finish: date | None = None

    actual_start: date | None = None
    actual_finish: date | None = None

    progress: int | None = Field(
        default=None,
        ge=0,
        le=100,
    )

    weight: float | None = Field(
        default=None,
        ge=0,
        le=100,
    )

    notes: str | None = None


class StoredTaskSchedule(BaseModel):
    # Raw historical values, including malformed legacy dates if present.
    duration: int | None = None
    planned_start: str | None = None
    planned_finish: str | None = None
    actual_start: str | None = None
    actual_finish: str | None = None
    planned_start_day: int | None = None
    planned_finish_day: int | None = None


class TaskScheduleResponse(BaseModel):
    duration: int | None = None
    planned_start: date | None = None
    planned_finish: date | None = None
    actual_start: date | None = None
    actual_finish: date | None = None
    planned_start_day: int | None = None
    planned_finish_day: int | None = None
    planned_schedule_status: str = "incomplete"
    actual_schedule_status: str = "not_started"
    stored_schedule: StoredTaskSchedule | None = None


class TaskResponse(TaskScheduleResponse):
    id: int
    project_id: int
    parent_task_id: int | None = None

    code: str
    name: str
    description: str | None = None

    status: str
    execution_state: str
    priority: str
    progress_type: str
    include_in_progress: bool


    progress: float | None
    cell_type: str = "leaf"
    stored_progress_type: str | None = None
    stored_progress: float | None = None
    progress_status: str = "valid"
    child_weight_total: float | None = None
    weight: float

    notes: str | None = None

    class Config:
        from_attributes = True


# =========================================
# Task Dependency
# =========================================

class TaskDependencyCreate(BaseModel):
    predecessor_task_id: int
    successor_task_id: int

    dependency_type: str = Field(
        default="FS",
        pattern="^(FS|SS|FF|SF)$",
    )

    lag_days: int = Field(
        default=0,
        ge=0,
    )


class TaskDependencyUpdate(BaseModel):
    dependency_type: str | None = Field(
        default=None,
        pattern="^(FS|SS|FF|SF)$",
    )

    lag_days: int | None = Field(
        default=None,
        ge=0,
    )


class TaskDependencyResponse(BaseModel):
    id: int

    predecessor_task_id: int
    successor_task_id: int

    dependency_type: str
    lag_days: int

    class Config:
        from_attributes = True


# =========================================
# Task Quantity
# =========================================

class TaskQuantityCreate(BaseModel):
    task_id: int
    unit: str

    original_quantity: float = Field(
        default=0,
        ge=0,
    )

    planned_quantity: float = Field(
        default=0,
        ge=0,
    )

    actual_quantity: float = Field(
        default=0,
        ge=0,
    )


class TaskQuantityResponse(BaseModel):
    id: int
    task_id: int
    unit: str

    original_quantity: float
    planned_quantity: float
    actual_quantity: float

    class Config:
        from_attributes = True


class TaskQuantityUpdate(BaseModel):
    unit: str | None = None

    original_quantity: float | None = Field(
        default=None,
        ge=0,
    )

    planned_quantity: float | None = Field(
        default=None,
        ge=0,
    )

    actual_quantity: float | None = Field(
        default=None,
        ge=0,
    )


# =========================================
# Task Progress
# =========================================

class TaskProgressResponse(BaseModel):
    task_id: int
    progress_type: str

    planned_quantity: float | None = None
    actual_quantity: float | None = None

    progress: float | None

    quantity_variance: float | None = None
    cell_type: str = "leaf"
    progress_status: str = "valid"


# =========================================
# Weighted Task Progress
# =========================================

class WeightedProgressChildResponse(BaseModel):
    task_id: int
    task_name: str

    progress: float | None
    weight: float
    contribution: float | None


class WeightedProgressResponse(BaseModel):
    task_id: int
    task_name: str
    progress_type: str

    progress: float | None
    total_weight: float
    progress_status: str = "valid"

    children: list[WeightedProgressChildResponse]


# =========================================
# Project Progress
# =========================================

class ProjectProgressChildResponse(BaseModel):
    task_id: int
    task_name: str

    progress: float | None
    weight: float
    contribution: float | None


class ProjectProgressResponse(BaseModel):
    project_id: int
    project_name: str

    progress: float | None
    total_weight: float
    progress_status: str = "valid"

    children: list[ProjectProgressChildResponse]


# =========================================
# Weight Validation
# =========================================

class WeightValidationResponse(BaseModel):
    task_id: int
    task_name: str

    total_weight: float
    is_valid: bool


# =========================================
# Task Quantity History
# =========================================

class TaskQuantityHistoryResponse(BaseModel):
    id: int
    task_quantity_id: int

    previous_quantity: float
    recorded_quantity: float
    quantity_change: float

    recorded_at: datetime

    class Config:
        from_attributes = True


# =========================================
# Task Progress History
# =========================================

class TaskProgressHistoryResponse(BaseModel):
    id: int
    task_id: int

    previous_progress: float
    recorded_progress: float
    progress_change: float

    recorded_at: datetime

    class Config:
        from_attributes = True


# =========================================
# WBS Tree
# =========================================

class WBSTaskResponse(TaskScheduleResponse):
    id: int
    project_id: int
    parent_task_id: int | None = None

    code: str
    name: str
    # Read-only calendar projections (stored offsets stay separate).
    planned_start_day_from_date: int | None = None
    planned_finish_day_from_date: int | None = None

    status: str
    execution_state: str
    priority: str
    progress_type: str

    progress: float | None
    cell_type: str = "leaf"
    stored_progress_type: str | None = None
    stored_progress: float | None = None
    progress_status: str = "valid"
    child_weight_total: float | None = None
    weight: float

    include_in_progress: bool

    children: list["WBSTaskResponse"] = []


class NetworkIssue(BaseModel):
    code: str
    task_id: int | None = None
    dependency_id: int | None = None


class NetworkActivityResponse(BaseModel):
    task_id: int
    duration: int
    duration_source: str
    early_start_day: int
    early_finish_day: int
    late_start_day: int
    late_finish_day: int
    total_float: int | None = None
    critical: bool | None = None
    contains_critical: bool
    early_start_date: date | None = None
    early_finish_date: date | None = None
    late_start_date: date | None = None
    late_finish_date: date | None = None


class NetworkScheduleResponse(BaseModel):
    project_id: int
    reference_date: date | None = None
    status: str
    duration: int | None = None
    finish_date: date | None = None
    activities: list[NetworkActivityResponse]
    dependencies: list[TaskDependencyResponse]
    critical_dependency_ids: list[int]
    issues: list[NetworkIssue]
    warnings: list[NetworkIssue]


class ProjectWBSResponse(BaseModel):
    project_id: int
    project_name: str
    schedule_reference_date: date | None = None

    tasks: list[WBSTaskResponse]


# =========================================
# Project Setup Wizard
# =========================================

class ProjectSetupTask(BaseModel):
    code: str
    name: str
    description: str | None = None

    status: str = "not_started"
    priority: str = "medium"

    progress_type: str = "manual"
    include_in_progress: bool = True

    duration: int | None = Field(default=None, ge=1)
    planned_start: date | None = None
    planned_finish: date | None = None

    actual_start: date | None = None
    actual_finish: date | None = None

    progress: float = 0
    weight: float = 0

    notes: str | None = None


class ProjectSetupCreate(BaseModel):
    project: ProjectCreate
    main_operations: list[ProjectSetupTask]


# =========================================
# Task Execution Readiness
# =========================================
class TaskBlockingReason(BaseModel):
    source: str = "dependency"

    predecessor_task_id: int | None = None
    predecessor_task_name: str | None = None
    predecessor_status: str | None = None
    dependency_type: str | None = None

    constraint_id: int | None = None
    constraint_type: str | None = None
    constraint_status: str | None = None

    reason: str

class TaskReadinessResponse(BaseModel):
    task_id: int
    task_name: str

    readiness: str

    blocking_reasons: list[TaskBlockingReason]

class TaskExecutionConstraintCreate(BaseModel):
    constraint_type: str = "other"
    description: str = Field(min_length=1, max_length=5000)


class TaskExecutionConstraintUpdate(BaseModel):
    constraint_type: str | None = None
    description: str | None = Field(
        default=None,
        min_length=1,
        max_length=5000,
    )
    status: str | None = None


class TaskExecutionConstraintResponse(BaseModel):
    id: int
    task_id: int
    constraint_type: str
    description: str
    status: str
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None = None

    class Config:
        from_attributes = True
# =========================================
# Task Execution Reports
# =========================================

class TaskExecutionReportCreate(BaseModel):
    task_id: int
    report_date: date
    period_quantity: float = Field(default=0, ge=0)
    notes: str | None = None


class TaskExecutionReportUpdate(BaseModel):
    period_quantity: float | None = Field(default=None, ge=0)
    notes: str | None = None
    reason: str = Field(min_length=1)


class TaskExecutionReportResponse(BaseModel):
    id: int
    task_id: int
    report_date: date
    period_quantity: float
    notes: str | None = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class TaskExecutionReportHistoryResponse(BaseModel):
    id: int
    report_id: int
    previous_quantity: float
    recorded_quantity: float
    reason: str
    changed_at: datetime

    class Config:
        from_attributes = True

# =========================================
# Non-persistent execution forecast
# =========================================

class ForecastInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: int = Field(gt=0, strict=True)
    remaining_days: int | None = Field(default=None, ge=1, le=365000, strict=True)
    not_before: date | None = None


class ForecastRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    baseline_version: int | None = Field(default=None, gt=0, strict=True)
    project_not_before: date | None = None
    inputs: list[ForecastInput] = Field(default_factory=list, max_length=20000)
    analyze_sensitivity: bool = Field(default=False, strict=True)
