from pathlib import Path

import pytest

from s1kit import cli, report, runner, suite
from s1kit.providers import KeywordProvider

ROOT = Path(__file__).parent.parent


def test_starter_template_is_the_example_suite():
    starter = ROOT / "src" / "s1kit" / "starter.yaml"
    example = ROOT / "examples" / "support-tickets.yaml"
    assert starter.read_text(encoding="utf-8") == example.read_text(encoding="utf-8")


def test_init_then_test_works_with_no_arguments(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["init"]) == 0
    assert (tmp_path / "s1kit.yaml").exists()
    assert cli.main(["test"]) == 0
    out = capsys.readouterr().out
    assert "keyword: 18/23 correct (78.3%)" in out
    assert (tmp_path / "results.jsonl").exists()


def test_init_does_not_overwrite_without_force(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "s1kit.yaml").write_text("mine")
    assert cli.main(["init"]) == 1
    assert (tmp_path / "s1kit.yaml").read_text() == "mine"
    assert cli.main(["init", "--force"]) == 0
    assert "questions:" in (tmp_path / "s1kit.yaml").read_text()


def test_missing_suite_points_to_init(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["test"]) == 2
    assert "s1kit init" in capsys.readouterr().err


def test_fail_under(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cli.main(["init"])
    assert cli.main(["test", "--fail-under", "0.7"]) == 0
    assert cli.main(["test", "--fail-under", "0.9"]) == 1


def test_markdown_report(tmp_path, capsys):
    results = tmp_path / "results.jsonl"
    runner.save([
        runner.Record("local", "1", "team", "a", "a", 1.0, True, 2.0),
        runner.Record("local", "2", "team", "a", None, 0.0, False, 3.5, "failed"),
        runner.Record("local", "3", "team", "b", "b", 0.9, True, 1.0),
    ], results)
    assert cli.main(["report", str(results), "--format", "markdown"]) == 0
    output = capsys.readouterr()
    assert output.out.splitlines() == [
        "| provider | question | n | accuracy | errors | p50 ms | p95 ms |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
        "| local | team | 3 | 66.7% | 1 | 2.0 | 3.5 |",
    ]
    assert "local: 2/3 correct (66.7%)" in output.err


def test_markdown_cells_keep_names_on_one_row():
    record = runner.Record(r"a\|b", "1", "分類\r\n<test> & *x*", "a", "a", 1.0, True, 2.0)
    lines = report.render_markdown(report.summarize([record])).splitlines()
    assert len(lines) == 3
    assert lines[2] == r"| a\\\|b | 分類<br>&lt;test&gt; &amp; \*x\* | 1 | 100.0% | 0 | 2.0 | 2.0 |"


def test_saved_results_reproduce_the_markdown_table(tmp_path, capsys):
    results = tmp_path / "results.jsonl"
    args = ["test", str(ROOT / "examples" / "support-tickets.yaml"), "--out", str(results)]
    assert cli.main(args + ["--format", "markdown", "--fail-under", "0.9"]) == 1
    run = capsys.readouterr()
    assert "decisions saved" in run.err
    assert "below --fail-under" in run.err
    assert cli.main(["report", str(results), "--format", "markdown"]) == 0
    assert run.out == capsys.readouterr().out

    assert cli.main(["report", str(results)]) == 0
    default = capsys.readouterr()
    assert "keyword: 18/23 correct (78.3%)" in default.out
    assert cli.main(["report", str(results), "--format", "text"]) == 0
    assert capsys.readouterr() == default


def test_concurrency_keeps_suite_order(tmp_path):
    s = suite.load(ROOT / "examples" / "support-tickets.yaml")
    providers = [KeywordProvider("a"), KeywordProvider("b")]
    serial = runner.run(s, providers)
    parallel = runner.run(s, providers, concurrency=8)
    key = lambda r: (r.provider, r.case, r.question, r.label, r.correct)  # noqa: E731
    assert [key(r) for r in parallel] == [key(r) for r in serial]



@pytest.mark.parametrize(("question", "expected", "diagnostic"), [
    ("type: score", "0", "question 'team': score criteria must be a non-empty list"),
    ("type: ranking", "billing", "question 'team': unknown question type"),
    ("type: choice, criteria: [billing, tech]", "returns", "case 1: invalid choice for 'team'"),
    ("type: score, criteria: [calm, upset]", "2", "case 1: invalid score for 'team'"),
    ("type: noul", "maybe", "case 1: invalid noul answer for 'team'"),
])
def test_invalid_suite_exits_before_writing_results(tmp_path, capsys, question, expected, diagnostic):
    path = tmp_path / "invalid.yaml"
    output = tmp_path / "results.jsonl"
    path.write_text(
        f"questions: {{team: {{{question}}}}}\ncases: [{{state: test, expect: {{team: {expected}}}}}]\n",
        encoding="utf-8",
    )

    assert cli.main(["test", str(path), "--out", str(output)]) == 2
    err = capsys.readouterr().err
    assert f"{path}: {diagnostic}" in err
    assert "Traceback" not in err
    assert not output.exists()
