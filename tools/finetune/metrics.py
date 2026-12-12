"""Scores a model's answers against expected labels and renders them as markdown; pure, no torch."""

from __future__ import annotations

from dataclasses import dataclass

from finetune.scenario import Label


@dataclass(frozen=True)
class Answer:
    """One situation asked twice: options in service order, then reversed."""

    id: str
    note: str
    state: str
    expected: Label
    choice: Label
    probabilities: dict[str, float]
    confidence: float
    reversed_choice: Label

    def to_json(self) -> dict:
        return {
            "id": self.id,
            "note": self.note,
            "state": self.state,
            "expected": self.expected.value,
            "choice": self.choice.value,
            "probabilities": self.probabilities,
            "confidence": self.confidence,
            "reversed_choice": self.reversed_choice.value,
        }


def _ratio(n: float, d: int) -> float:
    return n / d if d else 0.0


def score(answers: list[Answer], pairs: list[tuple[str, str, str]]) -> dict:
    """Metrics for one set; `pairs` are (id, id, fact) minimal pairs whose ids are among the answers."""
    by_id = {a.id: a for a in answers}
    n = len(answers)
    per_class = {}
    for label in Label:
        of = [a for a in answers if a.expected is label]
        right = sum(a.choice is label for a in of)
        per_class[label.value] = {
            "n": len(of),
            "correct": right,
            "accuracy": _ratio(right, len(of)),
        }
    confusion = {
        e.value: {
            c.value: sum(a.expected is e and a.choice is c for a in answers)
            for c in Label
        }
        for e in Label
    }
    pair_rows = [
        {
            "a": a,
            "b": b,
            "fact": fact,
            "expected": [by_id[a].expected.value, by_id[b].expected.value],
            "chosen": [by_id[a].choice.value, by_id[b].choice.value],
        }
        for a, b, fact in pairs
    ]
    correct = sum(a.choice is a.expected for a in answers)
    return {
        "n": n,
        "correct": correct,
        "accuracy": _ratio(correct, n),
        "always_continue": _ratio(
            sum(a.expected is Label.CONTINUE for a in answers), n
        ),
        "per_class": per_class,
        "confusion": confusion,
        "pairs": {
            "n": len(pairs),
            "both_right": sum(r["chosen"] == r["expected"] for r in pair_rows),
            "changed": sum(r["chosen"][0] != r["chosen"][1] for r in pair_rows),
            "rows": pair_rows,
        },
        "reversed_agreement": _ratio(
            sum(a.choice is a.reversed_choice for a in answers), n
        ),
        "mean_confidence": _ratio(sum(a.confidence for a in answers), n),
        "misses": [a.to_json() for a in answers if a.choice is not a.expected],
    }


def _pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def set_markdown(title: str, m: dict, max_misses: int = 50) -> list[str]:
    labels = [label.value for label in Label]
    out = [
        f"## {title}",
        "",
        f"- Accuracy: {m['correct']}/{m['n']} ({_pct(m['accuracy'])}); always `continue`: {_pct(m['always_continue'])}",
        "- Per class: "
        + ", ".join(
            f"{c} {v['correct']}/{v['n']} ({_pct(v['accuracy'])})"
            for c, v in m["per_class"].items()
        ),
        f"- Minimal pairs: both right {m['pairs']['both_right']}/{m['pairs']['n']},"
        f" answer changed {m['pairs']['changed']}/{m['pairs']['n']}",
        f"- Same choice with options reversed: {_pct(m['reversed_agreement'])}",
        f"- Mean confidence: {m['mean_confidence']:.3f}",
        "",
        "Confusion (rows expected, columns chosen):",
        "",
        "| expected | " + " | ".join(labels) + " |",
        "| --- |" + " --- |" * len(labels),
    ]
    out += [
        f"| {e} | " + " | ".join(str(m["confusion"][e][c]) for c in labels) + " |"
        for e in labels
    ]
    misses = m["misses"]
    out += [
        "",
        f"Misses ({len(misses)}{f', first {max_misses}' if len(misses) > max_misses else ''}):",
        "",
    ]
    if misses:
        out += [
            "| id | note | expected | chosen | probabilities |",
            "| --- | --- | --- | --- | --- |",
        ]
        for a in misses[:max_misses]:
            probs = " ".join(
                f"{k} {v:.2f}" for k, v in sorted(a["probabilities"].items())
            )
            out.append(
                f"| {a['id']} | {a['note']} | {a['expected']} | {a['choice']} | {probs} |"
            )
    return out + [""]


def report_markdown(name: str, checkpoint: str, sets: dict[str, dict]) -> str:
    out = [f"# Evaluation: {name}", "", f"Checkpoint `{checkpoint}`.", ""]
    for title, m in sets.items():
        out += set_markdown(title, m)
    return "\n".join(out)


def compare_markdown(reports: dict[str, dict]) -> str:
    """Side by side: `reports` maps a run name to its report.json content."""
    names = list(reports)
    sets = [
        s
        for s in next(iter(reports.values()))["sets"]
        if all(s in r["sets"] for r in reports.values())
    ]
    out = ["# Comparison: " + " vs ".join(names), ""]
    header = [
        "| metric | " + " | ".join(names) + " |",
        "| --- |" + " --- |" * len(names),
    ]
    for s in sets:
        ms = [reports[n]["sets"][s] for n in names]
        rows = [
            (
                "accuracy",
                [f"{m['correct']}/{m['n']} ({_pct(m['accuracy'])})" for m in ms],
            ),
            ("always continue", [_pct(m["always_continue"]) for m in ms]),
            *(
                (
                    c,
                    [
                        f"{m['per_class'][c]['correct']}/{m['per_class'][c]['n']}"
                        for m in ms
                    ],
                )
                for c in (label.value for label in Label)
            ),
            (
                "pairs both right",
                [f"{m['pairs']['both_right']}/{m['pairs']['n']}" for m in ms],
            ),
            (
                "pairs changed",
                [f"{m['pairs']['changed']}/{m['pairs']['n']}" for m in ms],
            ),
            ("reversed agreement", [_pct(m["reversed_agreement"]) for m in ms]),
            ("mean confidence", [f"{m['mean_confidence']:.3f}" for m in ms]),
        ]
        out += [f"## {s}", "", *header]
        out += [f"| {k} | " + " | ".join(v) + " |" for k, v in rows]
        out.append("")
    return "\n".join(out)
