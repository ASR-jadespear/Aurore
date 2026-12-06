from contextlib import contextmanager
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from psycopg import errors as pg_errors
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

DbRole = Literal["aurore_patient_db", "aurore_doctor_db", "aurore_admin_db", "aurore_report_db"]

ROLE_MAP: dict[str, DbRole] = {
    "patient": "aurore_patient_db",
    "doctor": "aurore_doctor_db",
    "admin": "aurore_admin_db",
    "report": "aurore_report_db",
}


def apply_rls_context(db: Session, *, role_code: str, user_id: UUID | None) -> None:
    """Bind PostgreSQL session role + RLS session variables for the current transaction."""
    db_role = ROLE_MAP[role_code]
    db.execute(text(f"SET LOCAL ROLE {db_role}"))
    db.execute(
        text("SELECT set_config('app.current_user_id', :uid, true)"),
        {"uid": str(user_id) if user_id is not None else ""},
    )
    db.execute(
        text("SELECT set_config('app.current_role', :role, true)"),
        {"role": role_code},
    )


@contextmanager
def rls_transaction(db: Session, *, role_code: str, user_id: UUID | None):
    with db.begin():
        apply_rls_context(db, role_code=role_code, user_id=user_id)
        yield db


def call_procedure_autocommit(
    engine: Engine,
    *,
    role_code: str,
    user_id: UUID | None,
    proc_call_sql: str,
    params: tuple,
) -> None:
    """Invoke a transaction-controlled PL/pgSQL procedure outside an enclosing BEGIN/COMMIT block.

    Per Design Report §7.2, procedures execute COMMIT internally on success and roll back on failure,
    so we must use an autocommit DBAPI connection while binding the RLS role/context.
    """
    db_role = ROLE_MAP[role_code]
    raw_conn = engine.raw_connection()
    driver_conn = raw_conn.driver_connection
    prev_autocommit = driver_conn.autocommit
    try:
        driver_conn.rollback()
        driver_conn.autocommit = True
        with driver_conn.cursor() as cur:
            cur.execute(f"SET ROLE {db_role}")
            cur.execute("SELECT set_config('app.current_user_id', %s, false)", (str(user_id) if user_id else "",))
            cur.execute("SELECT set_config('app.current_role', %s, false)", (role_code,))
            cur.execute(proc_call_sql, params)
    except pg_errors.UniqueViolation as exc:
        raise HTTPException(409, str(exc).split("\n", 1)[0]) from exc
    except (pg_errors.CheckViolation, pg_errors.ForeignKeyViolation, pg_errors.RaiseException) as exc:
        msg = str(exc).split("\n", 1)[0]
        status = 404 if "not found" in msg.lower() else 409 if ("already" in msg.lower() or "not available" in msg.lower()) else 422
        raise HTTPException(status, msg) from exc
    finally:
        try:
            with driver_conn.cursor() as cur:
                cur.execute("RESET ROLE")
                cur.execute("SELECT set_config('app.current_user_id', '', false)")
                cur.execute("SELECT set_config('app.current_role', '', false)")
        except Exception:
            pass
        driver_conn.autocommit = prev_autocommit
        raw_conn.close()
