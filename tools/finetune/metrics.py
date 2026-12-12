"""Scores a model's answers against expected labels and renders them as markdown; pure, no torch."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Answer:
    """One situation asked twice: options in service order, then reversed."""

    id: str
    note: str
    state: str
    expected: str
    choice: str
    probabilities: dict[str, float]
    confidence: float
    reversed_choice: str

    def to_json(self) -> dict:
        return {
            "id": self.id,
            "note": self.note,
            "state": self.state,
            "expected": self.expected,
            "choice": self.choice,
            "probabilities": self.probabilities,
            "confidence": self.confidence,
            "reversed_choice": self.reversed_choice,
        }


def _ratio(n: float, d: int) -> float:
    return n / d if d else 0.0


def score(
    answers: list[Answer], pairs: list[tuple[str, str, str]], options: tuple[str, ...]
) -> dict:
    """Metrics for one set asked with `options`; `pairs` are (id, id, fact) minimal pairs whose ids are among the
    answers."""
    by_id = {a.id: a for a in answers}
    n = len(answers)
    per_class = {}
    for label in options:
        of = [a for a in answers if a.expected == label]
        right = sum(a.choice == label for a in of)
        per_class[label] = {
            "n": len(of),
            "correct": right,
            "accuracy": _ratio(right, len(of)),
        }
    confusion = {
        e: {c: sum(a.expected == e and a.choice == c for a in answers) for c in options}
        for e in options
    }
    pair_rows = [
        {
            "a": a,
            "b": b,
            "fact": fact,
            "expected": [by_id[a].expected, by_id[b].expected],
            "chosen": [by_id[a].choice, by_id[b].choice],
        }
        for a, b, fact in pairs
    ]
    correct = sum(a.choice == a.expected for a in answers)
    return {
        "options": list(options),
        "n": n,
        "correct": correct,
        "accuracy": _ratio(correct, n),
        "always_continue": _ratio(
            sum(a.expected == "continue" for a in answers), n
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
            sum(a.choice == a.reversed_choice for a in answers), n
        ),
        "mean_confidence": _ratio(sum(a.confidence for a in answers), n),
        "misses": [a.to_json() for a in answers if a.choice != a.expected],
    }


def _pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def set_markdown(title: str, m: dict, max_misses: int = 50) -> list[str]:
    labels = m["options"]
    out = [
        f"## {title}",
        "",
        "Options offered: " + ", ".join(f"`{o}`" for o in labels),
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


def report_markdown(
    name: str, checkpoint: str, sets: dict[str, dict], hold_out: tuple[str, ...] = ()
) -> str:
    out = [f"# Evaluation: {name}", "", f"Checkpoint `{checkpoint}`.", ""]
    if hold_out:
        out += [
            "Never offered in training: "
            + ", ".join(f"`{o}`" for o in hold_out)
            + ". Its rows measure how well the model reads an untrained option's description.",
            "",
        ]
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
    held = [
        f"{n} never offered {', '.join(f'`{o}`' for o in r['hold_out'])} in training"
        for n, r in reports.items()
        if r.get("hold_out")
    ]
    if held:
        out += ["Held out: " + "; ".join(held) + ".", ""]
    header = [
        "| metric | " + " | ".join(names) + " |",
        "| --- |" + " --- |" * len(names),
    ]
    for s in sets:
        ms = [reports[n]["sets"][s] for n in names]
        # Options in the first report's order, then those only another report has.
        classes = list(dict.fromkeys(c for m in ms for c in m["per_class"]))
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
                        (
                            f"{m['per_class'][c]['correct']}/{m['per_class'][c]['n']}"
                            if c in m["per_class"]
                            else "-"
                        )
                        for m in ms
                    ],
                )
                for c in classes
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
