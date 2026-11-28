from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

from .config import DB_PATH, ensure_data_directories


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    ensure_data_directories()
    connection = sqlite3.connect(DB_PATH, timeout=30)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA foreign_keys=ON")
        with connection:
            yield connection
    finally:
        connection.close()


def init_db() -> None:
    with connect() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'draft',
                progress INTEGER NOT NULL DEFAULT 0,
                current_stage TEXT,
                error TEXT,
                mapping_json TEXT NOT NULL DEFAULT '{}',
                processing_options_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                row_count INTEGER NOT NULL DEFAULT 0,
                sample_count INTEGER NOT NULL DEFAULT 0,
                gene_count INTEGER NOT NULL DEFAULT 0,
                variant_count INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS project_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                display_name TEXT NOT NULL,
                path TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                delimiter TEXT,
                columns_json TEXT NOT NULL,
                UNIQUE(project_id, path)
            );
            """
        )
        columns = {row[1] for row in db.execute("PRAGMA table_info(projects)").fetchall()}
        if "processing_options_json" not in columns:
            db.execute("ALTER TABLE projects ADD COLUMN processing_options_json TEXT NOT NULL DEFAULT '{}'")


def _project_from_row(row: sqlite3.Row) -> dict[str, Any]:
    project = dict(row)
    project["mapping"] = json.loads(project.pop("mapping_json") or "{}")
    project["processing_options"] = json.loads(project.pop("processing_options_json") or "{}")
    return project


def create_project(name: str, description: str = "") -> dict[str, Any]:
    project_id = uuid.uuid4().hex[:12]
    now = utc_now()
    with connect() as db:
        db.execute(
            "INSERT INTO projects (id, name, description, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (project_id, name.strip(), description.strip(), now, now),
        )
    return get_project(project_id)


def list_projects() -> list[dict[str, Any]]:
    with connect() as db:
        rows = db.execute(
            """
            SELECT p.*, COUNT(f.id) AS file_count
            FROM projects p
            LEFT JOIN project_files f ON f.project_id = p.id
            GROUP BY p.id
            ORDER BY p.updated_at DESC
            """
        ).fetchall()
    return [{**_project_from_row(row), "file_count": row["file_count"]} for row in rows]


def get_project(project_id: str) -> dict[str, Any]:
    with connect() as db:
        row = db.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if row is None:
            raise KeyError(project_id)
        count = db.execute("SELECT COUNT(*) FROM project_files WHERE project_id = ?", (project_id,)).fetchone()[0]
    return {**_project_from_row(row), "file_count": count}


def delete_project(project_id: str) -> bool:
    with connect() as db:
        cursor = db.execute("DELETE FROM projects WHERE id = ?", (project_id,))
    return cursor.rowcount > 0


def update_project(project_id: str, **values: Any) -> dict[str, Any]:
    allowed = {
        "name", "description", "status", "progress", "current_stage", "error",
        "row_count", "sample_count", "gene_count", "variant_count",
    }
    fields = {key: value for key, value in values.items() if key in allowed}
    fields["updated_at"] = utc_now()
    assignments = ", ".join(f"{field} = ?" for field in fields)
    with connect() as db:
        cursor = db.execute(
            f"UPDATE projects SET {assignments} WHERE id = ?",
            (*fields.values(), project_id),
        )
        if cursor.rowcount == 0:
            raise KeyError(project_id)
    return get_project(project_id)


def set_mapping(project_id: str, mapping: dict[str, str], processing_options: dict[str, Any] | None = None) -> dict[str, Any]:
    with connect() as db:
        cursor = db.execute(
            "UPDATE projects SET mapping_json = ?, processing_options_json = ?, updated_at = ? WHERE id = ?",
            (json.dumps(mapping), json.dumps(processing_options or {}), utc_now(), project_id),
        )
        if cursor.rowcount == 0:
            raise KeyError(project_id)
    return get_project(project_id)


def replace_project_files(project_id: str, files: list[dict[str, Any]]) -> None:
    with connect() as db:
        db.execute("DELETE FROM project_files WHERE project_id = ?", (project_id,))
        db.executemany(
            """
            INSERT INTO project_files
                (project_id, display_name, path, size_bytes, delimiter, columns_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    project_id,
                    item["display_name"],
                    item["path"],
                    item["size_bytes"],
                    item.get("delimiter"),
                    json.dumps(item["columns"]),
                )
                for item in files
            ],
        )
        db.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (utc_now(), project_id))


def list_project_files(project_id: str) -> list[dict[str, Any]]:
    with connect() as db:
        rows = db.execute(
            "SELECT * FROM project_files WHERE project_id = ? ORDER BY display_name",
            (project_id,),
        ).fetchall()
    return [
        {**dict(row), "columns": json.loads(row["columns_json"])}
        for row in rows
    ]
