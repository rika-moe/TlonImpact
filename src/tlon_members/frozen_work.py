import sqlite3

from tlon_foundation.paths import TlonPaths
from tlon_members.recovery import RecoveryBlockedError


def has_frozen_work(agent_id: str, tlon_paths: TlonPaths) -> bool:
    diagnostic = legacy_work_error(agent_id, tlon_paths)
    if diagnostic:
        raise RecoveryBlockedError(diagnostic)
    database = tlon_paths.agent_program_database_file(agent_id)
    if not database.exists():
        return False
    try:
        with sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True) as connection:
            if not connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='entry_programs'"
            ).fetchone():
                return False
            return bool(
                connection.execute(
                    "SELECT 1 FROM runs r LEFT JOIN entry_programs e USING(run_id) "
                    "WHERE e.run_id IS NOT NULL AND ((r.completed=0 AND r.error IS NULL) "
                    "OR (e.scheduling_edn IS NOT NULL AND e.scheduling_applied=0)) LIMIT 1"
                ).fetchone()
            )
    except (sqlite3.Error, OSError) as error:
        raise RecoveryBlockedError(
            f"Frozen program scan blocked for {database}: {error}"
        ) from error


def legacy_work_error(agent_id: str, tlon_paths: TlonPaths) -> str | None:
    problems: list[str] = []
    database = tlon_paths.agent_program_database_file(agent_id)
    if database.exists():
        try:
            with sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True) as connection:
                tables = {
                    row[0]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    )
                }
                if "runs" not in tables:
                    raise ValueError("unrecognized program database")
                query = "SELECT run_id FROM runs WHERE completed=0 AND error IS NULL"
                if "entry_programs" in tables:
                    query += " AND run_id NOT IN (SELECT run_id FROM entry_programs)"
                unfinished = [row[0] for row in connection.execute(query + " ORDER BY run_id")]
                if unfinished:
                    problems.append(f"{database}: unfinished legacy rule IDs={unfinished}")
        except (sqlite3.Error, ValueError, OSError) as error:
            problems.append(f"{database}: legacy rule scan failed: {error}")
    if not problems:
        return None
    return "Legacy recovery blocked; stage execution has been removed. " + "; ".join(problems)
