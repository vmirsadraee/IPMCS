"""Validate and remap a trusted, operator-selected reservoir transfer package.

The source is the existing ipmcs-demo-transfer-v1 export, not a user upload
or a live project's rows. No account, session, membership or audit imports.
Only the known project schema and snapshot formats are supported.
"""
import argparse
from collections import defaultdict
from copy import deepcopy
import json
import os
from pathlib import Path
import re

from baseline_service import digest_of
from database import Base
import models  # register the known schema

FORMAT = "ipmcs-demo-transfer-v1"
SOURCE_REVISION = "35e9c7a2d8b1"
SOURCE_CODE = "DEMO-RESERVOIR-01"
MAX_BYTES = 8 * 1024 * 1024
MAX_ROWS = 10000

# Insertion order and project-local selectors. The reverse order is used
# only for an explicitly tracked personal demo's complete removal.
TASKS = "(SELECT id FROM tasks WHERE project_id = :pid)"
QUANTITIES = f"(SELECT id FROM task_quantities WHERE task_id IN {TASKS})"
REPORTS = f"(SELECT id FROM task_execution_reports WHERE task_id IN {TASKS})"
BASELINES = "(SELECT id FROM project_schedule_baselines WHERE project_id = :pid)"
RESOURCES = "(SELECT id FROM project_resources WHERE project_id = :pid)"
PLANS = f"(SELECT id FROM task_resource_plans WHERE task_id IN {TASKS} OR resource_id IN {RESOURCES})"
TABLES = {
    "projects": "id = :pid",
    "project_calendar_exceptions": "project_id = :pid",
    "tasks": "project_id = :pid",
    "task_progress_history": f"task_id IN {TASKS}",
    "task_dependencies": f"predecessor_task_id IN {TASKS} OR successor_task_id IN {TASKS}",
    "task_execution_constraints": f"task_id IN {TASKS}",
    "task_quantities": f"task_id IN {TASKS}",
    "task_quantity_history": f"task_quantity_id IN {QUANTITIES}",
    "task_execution_reports": f"task_id IN {TASKS}",
    "task_execution_report_history": f"report_id IN {REPORTS}",
    "task_execution_baselines": f"task_id IN {TASKS}",
    "project_schedule_baselines": "project_id = :pid",
    "project_baseline_progress_observations": f"baseline_id IN {BASELINES}",
    "project_resource_settings": "project_id = :pid",
    "project_resources": "project_id = :pid",
    "task_resource_plans": f"task_id IN {TASKS} OR resource_id IN {RESOURCES}",
    "task_resource_usage": f"plan_id IN {PLANS}",
    "project_cost_baselines": "project_id = :pid",
}
REFS = {
    "project_calendar_exceptions": {"project_id": "projects"},
    "tasks": {"project_id": "projects", "parent_task_id": "tasks"},
    "task_progress_history": {"task_id": "tasks"},
    "task_dependencies": {"predecessor_task_id": "tasks", "successor_task_id": "tasks"},
    "task_execution_constraints": {"task_id": "tasks"},
    "task_quantities": {"task_id": "tasks"},
    "task_quantity_history": {"task_quantity_id": "task_quantities"},
    "task_execution_reports": {"task_id": "tasks"},
    "task_execution_report_history": {"report_id": "task_execution_reports"},
    "task_execution_baselines": {"task_id": "tasks"},
    "project_schedule_baselines": {"project_id": "projects"},
    "project_baseline_progress_observations": {"baseline_id": "project_schedule_baselines"},
    "project_resource_settings": {"project_id": "projects"},
    "project_resources": {"project_id": "projects"},
    "task_resource_plans": {"task_id": "tasks", "resource_id": "project_resources"},
    "task_resource_usage": {"plan_id": "task_resource_plans"},
    "project_cost_baselines": {"project_id": "projects"},
}


def key_of(table):
    return "project_id" if table == "project_resource_settings" else "id"


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def dict_fields(value, required, optional=()):
    require(isinstance(value, dict) and set(required) <= set(value) <= set(required) | set(optional),
            "Unsupported snapshot fields.")


def valid_id(value):
    return type(value) is int and 0 < value < 2**63


def mapped(maps, table, value, *, optional=False):
    if optional and value is None:
        return None
    require(valid_id(value) and value in maps[table], f"Missing or foreign identity in {table}.")
    return maps[table][value]


def scope_hashes(rows):
    """Compute the exact frozen hierarchy scope hashes, not live scope hashes."""
    by_id = {}
    children = defaultdict(list)
    for row in rows:
        task, parent = row["task_id"], row["parent_task_id"]
        require(valid_id(task) and task not in by_id, "Duplicate frozen task.")
        by_id[task] = row
        children[parent].append(task)
    require(bool(by_id), "Empty frozen hierarchy.")
    require(all(parent is None or parent in by_id for parent in children), "Missing frozen parent.")
    order, seen, stack = [], set(), list(children[None])
    while stack:
        ident = stack.pop()
        require(ident not in seen, "Invalid frozen hierarchy.")
        order.append(ident)
        seen.add(ident)
        stack.extend(children[ident])
    require(seen == set(by_id), "Cyclic or disconnected frozen hierarchy.")
    result = {}
    for ident in reversed(order):
        result[ident] = digest_of([(child, result[child]) for child in sorted(children[ident])])
    return result


SCHEDULE_FIELDS = ("format_version", "project_id", "project_code", "project_name", "source",
                   "reference_date", "working_weekdays", "planned_start", "planned_finish",
                   "activities", "dependencies", "critical_dependency_ids", "warnings", "duration")
ACTIVITY_FIELDS = ("task_id", "parent_task_id", "code", "name", "depth", "scope", "composite",
                   "weight", "include_in_progress", "progress_type", "duration", "planned_start",
                   "planned_finish", "start_day", "finish_day", "total_float", "critical", "contains_critical")
LINK_FIELDS = ("id", "predecessor_task_id", "successor_task_id", "dependency_type", "lag_days")
OBS_FIELDS = ("format_version", "baseline_digest", "observed_on", "actual_progress", "leaves")
COST_FIELDS = ("schema_version", "currency", "cells", "plans", "budget_cost", "leaf_count",
               "covered_leaf_count", "missing_task_ids", "placeholder_task_ids", "partial")
CELL_FIELDS = ("task_id", "parent_task_id", "code", "name", "composite", "execution_leaf")
PLAN_FIELDS = ("task_id", "resource_id", "quantity", "rate", "planned_cost", "resource")


def remap_snapshots(data, maps, new_code):
    # All original digests are verified before any imported record is written.
    baseline_digests = {}
    for row in data["project_schedule_baselines"]:
        snapshot = json.loads(row["snapshot"])
        require(digest_of(snapshot) == row["digest"], "Schedule baseline checksum mismatch.")
        dict_fields(snapshot, SCHEDULE_FIELDS)
        require(snapshot["format_version"] == 1 and snapshot["project_id"] == row["project_id"],
                "Unsupported or foreign schedule baseline.")
        old_scopes = scope_hashes(snapshot["activities"])
        for activity in snapshot["activities"]:
            dict_fields(activity, ACTIVITY_FIELDS)
            require(activity["scope"] == old_scopes[activity["task_id"]], "Frozen scope checksum mismatch.")
            activity["task_id"] = mapped(maps, "tasks", activity["task_id"])
            activity["parent_task_id"] = mapped(maps, "tasks", activity["parent_task_id"], optional=True)
        new_scopes = scope_hashes(snapshot["activities"])
        for activity in snapshot["activities"]:
            activity["scope"] = new_scopes[activity["task_id"]]
        frozen_tasks = set(new_scopes)
        frozen_links = set()
        for link in snapshot["dependencies"]:
            dict_fields(link, LINK_FIELDS)
            link["id"] = mapped(maps, "task_dependencies", link["id"])
            require(link["id"] not in frozen_links, "Duplicate frozen link.")
            frozen_links.add(link["id"])
            for name in ("predecessor_task_id", "successor_task_id"):
                link[name] = mapped(maps, "tasks", link[name])
                require(link[name] in frozen_tasks, "Frozen link outside schedule scope.")
        snapshot["critical_dependency_ids"] = [
            mapped(maps, "task_dependencies", ident) for ident in snapshot["critical_dependency_ids"]]
        require(set(snapshot["critical_dependency_ids"]) <= frozen_links, "Foreign frozen critical link.")
        for warning in snapshot["warnings"]:
            dict_fields(warning, ("code",), ("task_id", "dependency_id"))
            for field, table in (("task_id", "tasks"), ("dependency_id", "task_dependencies")):
                if field in warning:
                    warning[field] = mapped(maps, table, warning[field], optional=True)
        snapshot["project_id"] = mapped(maps, "projects", row["project_id"])
        snapshot["project_code"] = new_code
        old_digest = row["digest"]
        new_digest = digest_of(snapshot)
        baseline_digests[row["id"]] = (old_digest, new_digest, frozen_tasks)
        row["snapshot"], row["digest"] = json.dumps(snapshot, ensure_ascii=False, allow_nan=False), new_digest

    observation_baselines = {row["id"]: row["baseline_id"] for row in data["project_baseline_progress_observations"]}
    for row in data["project_baseline_progress_observations"]:
        snapshot = json.loads(row["snapshot"])
        require(digest_of(snapshot) == row["digest"], "Observation checksum mismatch.")
        dict_fields(snapshot, OBS_FIELDS, ("previous_observation_id",))
        require(snapshot["format_version"] == 1, "Unsupported observation.")
        old_digest, new_digest, frozen_tasks = baseline_digests[row["baseline_id"]]
        require(snapshot["baseline_digest"] == old_digest and snapshot["actual_progress"] == row["actual_progress"],
                "Observation does not match frozen baseline.")
        snapshot["baseline_digest"] = new_digest
        for leaf in snapshot["leaves"]:
            dict_fields(leaf, ("task_id", "weight", "method", "progress"), ("planned_quantity", "actual_quantity", "unit"))
            leaf["task_id"] = mapped(maps, "tasks", leaf["task_id"])
            require(leaf["task_id"] in frozen_tasks, "Observation outside frozen scope.")
        if "previous_observation_id" in snapshot:
            previous = snapshot["previous_observation_id"]
            require(previous is None or (previous != row["id"] and observation_baselines.get(previous) == row["baseline_id"]),
                    "Foreign previous observation.")
            snapshot["previous_observation_id"] = mapped(maps, "project_baseline_progress_observations", previous, optional=True)
        row["snapshot"], row["digest"] = json.dumps(snapshot, ensure_ascii=False, allow_nan=False), digest_of(snapshot)

    for row in data["project_cost_baselines"]:
        snapshot = json.loads(row["snapshot"])
        require(digest_of(snapshot) == row["digest"], "Cost baseline checksum mismatch.")
        dict_fields(snapshot, COST_FIELDS)
        require(snapshot["schema_version"] == 1, "Unsupported cost baseline.")
        scope_hashes(snapshot["cells"])
        for cell in snapshot["cells"]:
            dict_fields(cell, CELL_FIELDS)
            cell["task_id"] = mapped(maps, "tasks", cell["task_id"])
            cell["parent_task_id"] = mapped(maps, "tasks", cell["parent_task_id"], optional=True)
        frozen_tasks = {cell["task_id"] for cell in snapshot["cells"]}
        for plan in snapshot["plans"]:
            dict_fields(plan, PLAN_FIELDS)
            dict_fields(plan["resource"], ("code", "name", "unit", "category"))
            plan["task_id"] = mapped(maps, "tasks", plan["task_id"])
            plan["resource_id"] = mapped(maps, "project_resources", plan["resource_id"])
            require(plan["task_id"] in frozen_tasks, "Budget allocation outside frozen scope.")
        for field in ("missing_task_ids", "placeholder_task_ids"):
            snapshot[field] = [mapped(maps, "tasks", ident) for ident in snapshot[field]]
            require(set(snapshot[field]) <= frozen_tasks, "Budget diagnostic outside frozen scope.")
        row["snapshot"], row["digest"] = json.dumps(snapshot, ensure_ascii=False, allow_nan=False), digest_of(snapshot)


def identities(data):
    maps = {}
    for table, rows in data.items():
        ids = [row[key_of(table)] for row in rows]
        require(all(valid_id(ident) for ident in ids) and len(set(ids)) == len(ids), f"Invalid IDs in {table}.")
        maps[table] = {ident: ident for ident in ids}
    for table, refs in REFS.items():
        for row in data[table]:
            for field, target in refs.items():
                mapped(maps, target, row[field], optional=(table, field) == ("tasks", "parent_task_id"))
    return maps


def remap_tables(original, maps, new_code):
    data = deepcopy(original)
    remap_snapshots(data, maps, new_code)
    for table, rows in data.items():
        key = key_of(table)
        for row in rows:
            row[key] = mapped(maps, table, row[key])
            for field, target in REFS.get(table, {}).items():
                if field != key:
                    row[field] = mapped(maps, target, row[field], optional=(table, field) == ("tasks", "parent_task_id"))
    data["projects"][0]["code"] = new_code
    return data


def read_template(path, expected=None):
    path = Path(path)
    require(path.is_absolute() and path.is_file(), "Template must be an existing absolute file.")
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    require(len(raw) <= MAX_BYTES, "Template exceeds size limit.")
    envelope = json.loads(raw)
    require(isinstance(envelope, dict) and set(envelope) == {"payload", "sha256"}, "Invalid template envelope.")
    payload = envelope["payload"]
    digest = digest_of(payload)
    require(envelope["sha256"] == digest and (expected is None or expected == digest), "Template checksum mismatch.")
    require(isinstance(payload, dict) and set(payload) == {"format", "schema_revision", "project_code", "tables"},
            "Invalid template fields.")
    require((payload["format"], payload["schema_revision"], payload["project_code"]) ==
            (FORMAT, SOURCE_REVISION, SOURCE_CODE), "Unsupported template format/schema/code.")
    data = payload["tables"]
    require(isinstance(data, dict) and set(data) == set(TABLES), "Unexpected template tables.")
    count = 0
    for table, rows in data.items():
        require(isinstance(rows, list), f"Invalid rows in {table}.")
        count += len(rows)
        columns = set(Base.metadata.tables[table].columns.keys())
        for row in rows:
            require(isinstance(row, dict) and set(row) == columns, f"Column mismatch in {table}.")
            require(all(value is None or type(value) in (str, int, float) for value in row.values()),
                    f"Unsupported SQLite value in {table}.")
    require(count <= MAX_ROWS, "Too many template rows.")
    require(len(data["projects"]) == 1 and data["projects"][0]["code"] == SOURCE_CODE and data["tasks"],
            "Expected one nonempty approved reservoir project.")
    maps = identities(data)
    scope_hashes([{"task_id": r["id"], "parent_task_id": r["parent_task_id"]} for r in data["tasks"]])
    # Exercise the exact identity remapper now, before enabling the template.
    remap_tables(data, maps, SOURCE_CODE)
    return data, digest


def configured_template():
    if os.getenv("IPMCS_DEMO_ENABLED") != "1":
        raise ValueError("Demo is disabled.")
    expected = os.getenv("IPMCS_DEMO_TEMPLATE_SHA256", "")
    require(re.fullmatch(r"[a-f0-9]{64}", expected), "Approved template digest is required.")
    return read_template(os.getenv("IPMCS_DEMO_TEMPLATE_PATH", ""), expected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="Absolute path to the existing reservoir JSON")
    args = parser.parse_args()
    try:
        rows, digest = read_template(args.input)
        for table in TABLES:
            print(f"{table}: {len(rows[table])}")
        print(f"Payload SHA256: {digest}")
        print("TEMPLATE VALIDATION PASS (read only; no database writes)")
    except (ValueError, OSError, KeyError, TypeError, OverflowError, RecursionError) as exc:
        print(f"TEMPLATE VALIDATION FAILED: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
