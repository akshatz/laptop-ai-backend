import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("run_tools", Path(__file__).parents[2] / "evals" / "run_tools.py")
run_tools = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_tools)


def test_correct_needs_every_expected_company_and_no_other():
    bel, tcs = run_tools.BEL, run_tools.TCS
    assert run_tools.correct([bel, tcs], ["TCS", "BEL"])
    assert not run_tools.correct([bel, tcs], ["BEL"])
    assert not run_tools.correct([bel], ["BEL", "Tofu"])
    assert run_tools.correct([], []) and not run_tools.correct([], [""])
