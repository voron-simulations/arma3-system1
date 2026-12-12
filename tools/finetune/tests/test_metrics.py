import json
import subprocess
import sys

import pytest

from finetune import compare, metrics
from finetune.metrics import Answer

C, R, F = "continue", "retreat", "flank"
OPTIONS = (C, F, R)


def _a(id, expected, choice, reversed_choice=None, confidence=0.5):
    probs = {label: (0.8 if label == choice else 0.1) for label in OPTIONS}
    return Answer(
        id,
        f"note {id}",
        f"state {id}",
        expected,
        choice,
        probs,
        confidence,
        reversed_choice or choice,
    )


ANSWERS = [
    _a("1", C, C, confidence=0.9),
    _a("2", C, F, reversed_choice=C, confidence=0.3),
    _a("3", R, R),
    _a("4", F, F),
    _a("5", F, C, confidence=0.1),
]
PAIRS = [("1", "3", "x"), ("2", "4", "y"), ("1", "2", "z")]


@pytest.fixture(scope="module")
def m():
    return metrics.score(ANSWERS, PAIRS, OPTIONS)


def test_accuracy_and_baseline(m):
    assert (m["n"], m["correct"]) == (5, 3)
    assert m["accuracy"] == pytest.approx(0.6)
    assert m["always_continue"] == pytest.approx(0.4)


def test_per_class(m):
    assert m["per_class"] == {
        "continue": {"n": 2, "correct": 1, "accuracy": 0.5},
        "flank": {"n": 2, "correct": 1, "accuracy": 0.5},
        "retreat": {"n": 1, "correct": 1, "accuracy": 1.0},
    }
    assert m["options"] == list(OPTIONS)


def test_confusion(m):
    assert m["confusion"]["continue"] == {"continue": 1, "flank": 1, "retreat": 0}
    assert m["confusion"]["flank"] == {"continue": 1, "flank": 1, "retreat": 0}
    assert sum(sum(row.values()) for row in m["confusion"].values()) == 5


def test_pairs(m):
    # 1/3: both right, changed. 2/4: 2 wrong, both flank, unchanged. 1/2: 2 wrong, changed.
    assert (m["pairs"]["n"], m["pairs"]["both_right"], m["pairs"]["changed"]) == (
        3,
        1,
        2,
    )


def test_reversed_confidence_misses(m):
    assert m["reversed_agreement"] == pytest.approx(0.8)
    assert m["mean_confidence"] == pytest.approx((0.9 + 0.3 + 0.5 + 0.5 + 0.1) / 5)
    assert [x["id"] for x in m["misses"]] == ["2", "5"]
    assert m["misses"][0]["probabilities"]["flank"] == 0.8


def test_empty_set():
    e = metrics.score([], [], OPTIONS)
    assert (
        e["accuracy"] == 0
        and e["mean_confidence"] == 0
        and e["per_class"]["continue"]["accuracy"] == 0
    )


def test_markdown(m):
    text = metrics.report_markdown("run", "/ckpt", {"hand": m})
    assert "# Evaluation: run" in text
    assert "Accuracy: 3/5 (60.0%); always `continue`: 40.0%" in text
    assert "| continue | 1 | 1 | 0 |" in text
    assert "Options offered: `continue`, `flank`, `retreat`" in text
    held = metrics.report_markdown("run", "/ckpt", {"hand": m}, ("cover",))
    assert "Never offered in training: `cover`" in held
    assert "| 5 | note 5 | flank | continue |" in text
    many = metrics.set_markdown(
        "x", metrics.score([_a(str(i), C, F) for i in range(5)], [], OPTIONS), max_misses=2
    )
    assert any("first 2" in line for line in many)


def test_compare(tmp_path, m, capsys):
    better = metrics.score(
        [_a(a.id, a.expected, a.expected) for a in ANSWERS], PAIRS, OPTIONS
    )
    # A set with an option the other report's set lacks, as a run trained with more options.
    wider = metrics.score(
        [_a("6", "cover", "cover")], [], ("continue", "cover", "flank", "retreat")
    )
    for name, sets, hold_out in (
        ("base", {"hand": m}, []),
        ("tuned", {"hand": better}, ["cover"]),
    ):
        (tmp_path / name).mkdir()
        (tmp_path / name / "report.json").write_text(
            json.dumps({"sets": {**sets, "wide": wider}, "hold_out": hold_out})
        )
    assert compare.main(["base", "tuned", "--eval", str(tmp_path)]) == 0
    text = (tmp_path / "compare-base-vs-tuned.md").read_text()
    assert "| metric | base | tuned |" in text
    assert "| accuracy | 3/5 (60.0%) | 5/5 (100.0%) |" in text
    assert "| flank | 1/2 | 2/2 |" in text
    assert "| cover | 1/1 | 1/1 |" in text
    assert "Held out: tuned never offered `cover` in training." in text
    assert "Written to" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        compare.main(["base", "--eval", str(tmp_path)])


def test_entry_point_usage():
    r = subprocess.run(
        [sys.executable, "-m", "finetune"], capture_output=True, text=True
    )
    assert r.returncode == 2 and "usage" in r.stderr


def test_entry_point_dispatch(monkeypatch, tmp_path):
    from finetune import __main__ as entry

    out = tmp_path / "d"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "finetune",
            "generate",
            "--out",
            str(out),
            "--train",
            "8",
            "--val",
            "4",
            "--test",
            "4",
        ],
    )
    assert entry.main() == 0 and (out / "train.jsonl").exists()
    monkeypatch.setattr(sys, "argv", ["finetune", "nope"])
    assert entry.main() == 2
