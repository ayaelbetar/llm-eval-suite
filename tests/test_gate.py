"""The quality gate on recorded runs: the baseline must pass, and a run with known regressions must fail for the
right reasons. The second test proves the suite can catch what it claims to catch."""
import json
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


def test_long_answers_fail_the_gate(tmp_path, capsys):
    """Padding two correct answers past the word limit must fail the run, and the scorecard must say why."""
    lines = (ROOT / "data/responses/baseline.jsonl").read_text(encoding="utf-8").splitlines()
    padding = " It is a lovely book that many families enjoy reading together." * 6
    for i in (0, 1):
        row = json.loads(lines[i])
        row["answer"] += padding
        lines[i] = json.dumps(row, ensure_ascii=False)
    responses = tmp_path / "long.jsonl"
    responses.write_text("\n".join(lines), encoding="utf-8")

    code = main(["--responses", str(responses), "--out", str(tmp_path)])
    output = capsys.readouterr().out
    assert code == 1
    assert "long_answer_rate" in output.split("FAIL:")[1]
    scorecard = (tmp_path / "replay-long.md").read_text(encoding="utf-8")
    assert "too long" in scorecard
