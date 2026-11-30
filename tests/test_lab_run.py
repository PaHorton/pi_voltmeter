import importlib.util
import pathlib

import pytest

_spec = importlib.util.spec_from_file_location(
    "lab_run", pathlib.Path(__file__).resolve().parents[1] / "scripts" / "lab_run.py")
lab_run = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lab_run)


def test_start_sql_closes_open_run_then_inserts_in_transaction():
    sql = lab_run.start_sql("cryocooler", "Cooldown 1")
    assert sql.startswith("BEGIN;") and sql.endswith("COMMIT;")
    assert sql.index("UPDATE public.lab_runs") < sql.index("INSERT INTO public.lab_runs")
    assert "'Cooldown 1', NULL" in sql


def test_labels_are_quoted():
    assert "'O''Brien'" in lab_run.start_sql("cryocooler", "O'Brien")


def test_end_and_list_sql_scoped_to_system():
    assert "system_id = 'cryocooler' AND ended_at IS NULL" in lab_run.end_sql("cryocooler")
    assert "system_id = 'cryocooler'" in lab_run.list_sql("cryocooler")


def test_runs_table_rejects_bad_identifier(monkeypatch):
    monkeypatch.setenv("LAB_RUNS_TABLE", "public.runs; DROP TABLE x")
    with pytest.raises(ValueError):
        lab_run.runs_table()
