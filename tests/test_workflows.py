"""Guards on the GitHub workflows (plain text checks, no YAML library needed)."""
import re
from pathlib import Path

W = Path(__file__).resolve().parent.parent / ".github" / "workflows"


def text(name):
    return (W / f"{name}.yml").read_text()


def test_workflow_inputs_never_pasted_into_shell():
    for f in W.glob("*.yml"):
        for block in re.findall(r"run: \|?\n?((?:\s{10,}.*\n?)+|.*)", f.read_text()):
            assert "${{ inputs." not in block, f"{f.name}: pass inputs through env:"


def test_every_sheet_login_is_main_only():
    for f in W.glob("*.yml"):
        t = f.read_text()
        if "google-github-actions/auth" in t:
            assert "github.ref == 'refs/heads/main'" in t, f"{f.name}: Sheet login allowed from any branch"


def test_scoring_still_runs_when_learning_fails():
    t = text("daily")
    step = t[t.index("- name: Score holdings"):]
    cond = step[:step.index("env:")]
    assert "!cancelled()" in cond


def test_manual_order_dates_get_the_holiday_check():
    t = text("orders")
    assert "inputs.date != ''" not in t and "steps.cal.outputs.open == 'true'" in t
