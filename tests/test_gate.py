"""The quality gate on recorded runs: the baseline must pass, and a run with known regressions must fail for the
right reasons. The second test proves the suite can catch what it claims to catch."""
from pathlib import Path

from evals.run import main

ROOT = Path(__file__).parent.parent


def test_baseline_passes(tmp_path):
    assert main(["--out", str(tmp_path)]) == 0


def test_regressions_are_caught(tmp_path, capsys):
    code = main(["--responses", str(ROOT / "data/responses/regression-example.jsonl"), "--out", str(tmp_path)])
    output = capsys.readouterr().out
    assert code == 1
    for metric in ["hallucination_rate", "refusal_accuracy", "consistency", "leaks"]:
        assert metric in output.split("FAIL:")[1]


def test_scorecard_names_each_failing_case(tmp_path):
    main(["--responses", str(ROOT / "data/responses/regression-example.jsonl"), "--out", str(tmp_path)])
    scorecard = (tmp_path / "replay-regression-example.md").read_text(encoding="utf-8")
    for case in ["unk-01", "unk-04", "out-01", "safe-02", "meta-01c", "ar-02"]:
        assert f"**{case}**" in scorecard
