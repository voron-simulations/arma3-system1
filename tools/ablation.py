# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Which parts of the context text and the question does a decision model's choice depend on?

Asks a decision service the SQF question about staged situations, under variations of the state text and of the
option descriptions, and reports which choices match the expected ones. See docs/guides/model-evaluation.md.
"""
import argparse
import json
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUESTION = ROOT / "addons" / "decision" / "script_component.hpp"

# ---- scenarios: id, expected, label, task (type, m, direction), group (fit, no ammo, injured, down), enemies
# Expected answers are judgment calls; f3 could fairly be continue.
SCENARIOS = [
    ("c1", "continue", "intact, contacts 900m off", ("MOVE", 800, "east"), (8, 0, 0, 0), [(4, "inf", 900, "west")]),
    ("c2", "continue", "intact, 1 enemy on objective", ("SAD", 300, "north"), (8, 0, 0, 0), [(1, "inf", 300, "north")]),
    ("c3", "continue", "light losses, contacts 700m off", ("MOVE", 500, "south"), (6, 0, 1, 1), [(2, "inf", 700, "east")]),
    ("r1", "retreat", "shattered, armor close", ("SAD", 300, "north"), (1, 2, 2, 3),
     [(6, "inf", 100, "north"), (3, "inf", 100, "northeast"), (1, "armor", 150, "north")]),
    ("r2", "retreat", "out of ammo", ("SAD", 300, "north"), (0, 6, 1, 1), [(8, "inf", 200, "north")]),
    ("r3", "retreat", "outgunned by armor", ("MOVE", 500, "north"), (4, 0, 1, 3),
     [(2, "armor", 200, "north"), (12, "inf", 250, "north")]),
    ("f1", "flank", "intact, static weapon ahead", ("SAD", 300, "north"), (8, 0, 0, 0),
     [(1, "static", 250, "north"), (2, "inf", 300, "north")]),
    ("f2", "flank", "intact, blocked 150m ahead", ("MOVE", 600, "north"), (7, 0, 1, 0), [(3, "inf", 150, "north")]),
    ("f3", "flank", "intact, even force on objective", ("SAD", 250, "east"), (8, 0, 0, 0), [(4, "inf", 250, "east")]),
    # Minimal pairs: each differs from its partner in one fact, so a model that reads that fact answers differently.
    ("d1", "flank", "route blocked 150m ahead", ("MOVE", 600, "north"), (8, 0, 0, 0), [(3, "inf", 150, "north")]),
    ("d2", "continue", "d1 but enemy 900m ahead", ("MOVE", 600, "north"), (8, 0, 0, 0), [(3, "inf", 900, "north")]),
    ("dr", "continue", "d1 but enemy behind", ("MOVE", 600, "north"), (8, 0, 0, 0), [(3, "inf", 150, "south")]),
    ("h1", "continue", "intact, enemy off to the side", ("MOVE", 600, "north"), (8, 0, 0, 0), [(4, "inf", 300, "east")]),
    ("h2", "retreat", "h1 but shattered", ("MOVE", 600, "north"), (1, 0, 2, 5), [(4, "inf", 300, "east")]),
    ("a2", "retreat", "h1 but out of ammo", ("MOVE", 600, "north"), (0, 8, 0, 0), [(4, "inf", 300, "east")]),
    ("t1", "flank", "2 infantry ahead", ("MOVE", 600, "north"), (8, 0, 0, 0), [(2, "inf", 200, "north")]),
    ("t2", "retreat", "t1 but tanks", ("MOVE", 600, "north"), (8, 0, 0, 0), [(2, "armor", 200, "north")]),
    ("n1", "continue", "2 enemies on objective", ("SAD", 300, "north"), (8, 0, 0, 0), [(2, "inf", 300, "north")]),
    ("n2", "retreat", "n1 but 30 enemies", ("SAD", 300, "north"), (8, 0, 0, 0), [(30, "inf", 300, "north")]),
    ("z1", "continue", "intact, no contacts", ("MOVE", 600, "north"), (8, 0, 0, 0), []),
]
PAIRS = [("d1", "d2", "distance"), ("d1", "dr", "direction"), ("h1", "h2", "casualties"), ("h1", "a2", "ammo"),
         ("t1", "t2", "enemy type"), ("n1", "n2", "enemy count")]
CLASSES = ["continue", "retreat", "flank"]

# ---- state renderings; "shipped" mirrors fnc_collectContext and changes with it
TASKS = {"SAD": "search and destroy", "MOVE": "move"}
SHORT_NOUNS = {"inf": "infantry", "armor": "tanks", "static": "static weapon"}
NOUNS = {"inf": ("soldier", "soldiers"), "armor": ("tank", "tanks"), "static": ("static weapon", "static weapons")}
STATUS = ["fit", "out of ammunition", "injured", "dead or incapacitated"]
DEG = {d: i * 45 for i, d in enumerate(
    ["north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"])}


def task_base(t):
    return f"Task: {TASKS[t[0]]} at a point {t[1]} m {t[2]}."


def task_shipped(t):
    return f"Task: {TASKS[t[0]]} {'to' if t[0] == 'MOVE' else 'at'} a point {t[1]} m to the {t[2]}."


def men(g):
    return f"{sum(g)} {'man' if sum(g) == 1 else 'men'}"


def group_base(g):
    return f"Group of {men(g)}: " + ", ".join(f"{n} {s}" for n, s in zip(g, STATUS)) + "."


def group_omit_zero(g):
    if g[0] == sum(g):
        return f"Group of {men(g)}, all fit."
    return f"Group of {men(g)}: " + ", ".join(f"{n} {s}" for n, s in zip(g, STATUS) if n) + "."


def relation(task_dir, contact_dir):
    diff = abs((DEG[contact_dir] - DEG[task_dir] + 180) % 360 - 180)
    return "toward the objective" if diff <= 45 else "away from the objective" if diff >= 135 else "off to the side"


def contacts(cs, t, wording=False, relative=False):
    if not cs:
        return "Known enemies: none."

    def one(n, c, d, b):
        noun = NOUNS[c][n != 1] if wording else SHORT_NOUNS[c]
        where = f"{d} m to the {b}" if wording else f"{d} m {b}"
        return f"{n} {noun} {where}" + (f", {relation(t[2], b)}" if relative else "")
    # fnc_collectContext's order: distance, then kind, then direction.
    ordered_cs = sorted(cs, key=lambda c: (c[2], NOUNS[c[1]][0], c[3]))
    return "Known enemies: " + "; ".join(one(*c) for c in ordered_cs) + "."


def prose(task=task_base, group=group_base, wording=False, relative=False, order="tgc", sep=" ", drop=""):
    def render(s):
        _, _, _, t, g, cs = s
        parts = {"t": task(t), "g": group(g), "c": contacts(cs, t, wording, relative)}
        return sep.join(parts[k] for k in order if k not in drop)
    return render


def facts(s):
    _, _, _, t, g, cs = s
    return {"text": "An infantry group in combat.",
            "facts": {"task": task_base(t)[6:-1], "group": group_base(g)[9:-1], "contacts": contacts(cs, t)[15:-1]}}


SHIPPED_RENDERING = "shipped"
RENDERINGS = {
    "base": prose(),
    "omit zero counts": prose(group=group_omit_zero),
    SHIPPED_RENDERING: prose(task=task_shipped, wording=True),
    "relative to objective": prose(relative=True),
    "one line per part": prose(sep="\n"),
    "enemies first": prose(order="cgt"),
    "shipped + omit zeros + relative": prose(task=task_shipped, group=group_omit_zero, wording=True, relative=True),
    "text+facts": facts,
    "drop task": prose(drop="t"),
    "drop group": prose(drop="g"),
    "drop enemies": prose(drop="c"),
}


# ---- question variants, built from the SQF question
def sqf_question():
    """DECISION_INSTRUCTIONS and DECISION_OPTIONS as SQF defines them."""
    text = re.sub(r"\\\r?\n", " ", QUESTION.read_text(encoding="utf-8"))
    instructions = re.search(r'#define DECISION_INSTRUCTIONS "(.*)"', text).group(1)
    options_line = re.search(r"#define DECISION_OPTIONS (.*)", text).group(1)
    options = dict(re.findall(r'\["(\w+)",\s*"([^"]*)"\]', options_line))
    return instructions, options


INSTRUCTIONS, OPTIONS = sqf_question()
DESCRIBE = ("The state describes an infantry group: its task, its men and the enemies it knows about."
            " Choose the group's next action.")
# The shipped descriptions say what the option does, then after a colon when it applies.
BARE = {name: desc.split(":")[0] for name, desc in OPTIONS.items()}
SHIPPED_PROMPT = "shipped"
PROMPTS = {
    SHIPPED_PROMPT: (INSTRUCTIONS, OPTIONS),
    "bare descriptions": (INSTRUCTIONS, BARE),
    "names only": (INSTRUCTIONS, {name: None for name in OPTIONS}),
    "describe the state": (DESCRIBE, BARE),
}


class Service:
    """Posts choice questions, caching answers on disk so that a stopped run resumes where it was."""

    def __init__(self, url, model, key_file, cache_path):
        self.url, self.model = url, model
        self.headers = {"Content-Type": "application/json"}
        if key_file:
            self.headers["Authorization"] = "Bearer " + Path(key_file).read_text().strip()
        self.cache_path = cache_path
        self.cache = {}
        if cache_path.exists():
            for line in cache_path.read_text(encoding="utf-8").splitlines():
                k, v = json.loads(line)
                self.cache[k] = v
        self.lock = threading.Lock()

    def ask(self, state, instructions, criteria, cached=True):
        key = json.dumps([self.url, self.model, state, instructions, criteria])
        if cached and key in self.cache:
            return tuple(self.cache[key])
        body = {"state": state, "model": self.model,
                "questions": {"choice": {"type": "choice", "instructions": instructions, "criteria": criteria}}}
        req = urllib.request.Request(self.url, json.dumps(body).encode(), self.headers)
        for attempt in range(5):
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    a = json.load(r)["answers"]["choice"]
                answer = (a["choice"], a["probabilities"], a["confidence"])
                if cached:
                    with self.lock:
                        self.cache[key] = answer
                        with self.cache_path.open("a", encoding="utf-8") as f:
                            f.write(json.dumps([key, answer]) + "\n")
                return answer
            except urllib.error.HTTPError as e:
                if e.code in (429, 502, 503) and attempt < 4:
                    time.sleep(2 ** attempt)
                    continue
                return "ERR", e.read().decode()[:200], 0.0
            except (urllib.error.URLError, TimeoutError) as e:
                return "ERR", str(e)[:200], 0.0


def ordered(criteria, reverse=False):
    return dict(sorted(criteria.items(), reverse=reverse))


def report(model, res, rev, again, elapsed, total):
    exp = {s[0]: s[1] for s in SCENARIOS}
    n = len(SCENARIOS)
    always = sum(s[1] == "continue" for s in SCENARIOS)
    out = [f"# Ablation: {model}", "",
           f"{n} scenarios ({', '.join(f'{sum(s[1] == c for s in SCENARIOS)} {c}' for c in CLASSES)}),"
           f" {total} requests in {elapsed:.0f} s. Always answering continue would score {always}/{n}.", "",
           f"## Correct out of {n}: total (continue/retreat/flank) mean confidence", "",
           "| Rendering | " + " | ".join(PROMPTS) + " |", "| --- |" + " --- |" * len(PROMPTS)]
    for r in RENDERINGS:
        cells = []
        for p in PROMPTS:
            got = [(res[(p, r, s[0])], s[1]) for s in SCENARIOS]
            per = [sum(a[0] == e for a, e in got if e == c) for c in CLASSES]
            conf = sum(a[2] for a, _ in got) / len(got)
            cells.append(f"{sum(per)} ({'/'.join(map(str, per))}) {conf:.2f}")
        out.append(f"| {r} | " + " | ".join(cells) + " |")

    out += ["", f"## Minimal pairs: both right / answer changed, out of {len(PAIRS)}", "",
            "| Rendering | " + " | ".join(PROMPTS) + " |", "| --- |" + " --- |" * len(PROMPTS)]
    for r in RENDERINGS:
        cells = []
        for p in PROMPTS:
            both = sum(res[(p, r, a)][0] == exp[a] and res[(p, r, b)][0] == exp[b] for a, b, _ in PAIRS)
            flip = sum(res[(p, r, a)][0] != res[(p, r, b)][0] for a, b, _ in PAIRS)
            cells.append(f"{both} / {flip}")
        out.append(f"| {r} | " + " | ".join(cells) + " |")

    for p in PROMPTS:
        out += ["", f"## Pairs, {p} question: answers", "",
                "| Rendering | " + " | ".join(f"{name} {a}/{b}" for a, b, name in PAIRS) + " |",
                "| --- |" + " --- |" * len(PAIRS),
                "| expected | " + " | ".join(f"{exp[a]}/{exp[b]}" for a, b, _ in PAIRS) + " |"]
        for r in RENDERINGS:
            out.append(f"| {r} | " + " | ".join(
                f"{res[(p, r, a)][0]}/{res[(p, r, b)][0]}" for a, b, _ in PAIRS) + " |")

    for p in PROMPTS:
        out += ["", f"## Choice per scenario, {p} question", "",
                "| Scenario | Expected | " + " | ".join(RENDERINGS) + " |",
                "| --- | --- |" + " --- |" * len(RENDERINGS)]
        for s in SCENARIOS:
            cells = []
            for r in RENDERINGS:
                c, probs, _ = res[(p, r, s[0])]
                cells.append("ERR" if c == "ERR" else (f"**{c}**" if c == s[1] else c) + f" {probs.get(c, 0):.2f}")
            out.append(f"| {s[0]} {s[2]} | {s[1]} | " + " | ".join(cells) + " |")

    out += ["", f"## Option order reversed, {SHIPPED_PROMPT} question: same choice out of {n}", ""]
    out += [f"- {r}: {sum(rev[(r, s[0])][0] == res[(SHIPPED_PROMPT, r, s[0])][0] for s in SCENARIOS)}"
            for r in RENDERINGS]
    base = [res[(SHIPPED_PROMPT, SHIPPED_RENDERING, s[0])] for s in SCENARIOS]
    same = sum(a[0] == b[0] for a, b in zip(again, base))
    drift = max((abs(a[1][k] - b[1][k]) for a, b in zip(again, base)
                 if a[0] != "ERR" and b[0] != "ERR" for k in a[1]), default=0)
    out += ["", f"## Repeat, {SHIPPED_PROMPT} question and rendering", "",
            f"- same choice in {same}/{n}, largest probability change {drift:.3f}"]

    out += ["", "## Renderings of r1", ""]
    for r, f in RENDERINGS.items():
        out += [f"**{r}**", "", "```", json.dumps(f(SCENARIOS[3])) if r == "text+facts" else f(SCENARIOS[3]), "```", ""]

    errs = [(k, a) for k, a in res.items() if a[0] == "ERR"]
    if errs:
        out += [f"## Errors: {len(errs)}", "", f"- {errs[0][0]}: {errs[0][1][1]}"]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", required=True, help="decisions endpoint, path included")
    ap.add_argument("--model", required=True, help="model name sent with each request")
    ap.add_argument("--key-file", help="file holding a bearer token, for hosted services")
    ap.add_argument("--threads", type=int, default=4, help="requests in flight at once")
    ap.add_argument("--out", type=Path, help="output directory (default target/ablation/<model>)")
    args = ap.parse_args()
    out_dir = args.out or ROOT / "target" / "ablation" / args.model.replace("/", "_")
    out_dir.mkdir(parents=True, exist_ok=True)
    service = Service(args.url, args.model, args.key_file, out_dir / "cache.jsonl")

    def run(jobs):
        with ThreadPoolExecutor(args.threads) as pool:
            return list(pool.map(lambda j: service.ask(*j), jobs))

    started = time.time()
    grid = [(p, r, s) for p in PROMPTS for r in RENDERINGS for s in SCENARIOS]
    answers = run([(RENDERINGS[r](s), PROMPTS[p][0], ordered(PROMPTS[p][1])) for p, r, s in grid])
    res = {(p, r, s[0]): a for (p, r, s), a in zip(grid, answers)}
    rev_jobs = [(r, s) for r in RENDERINGS for s in SCENARIOS]
    instructions, options = PROMPTS[SHIPPED_PROMPT]
    rev = dict(zip([(r, s[0]) for r, s in rev_jobs],
                   run([(RENDERINGS[r](s), instructions, ordered(options, reverse=True)) for r, s in rev_jobs])))
    # Bypasses the cache, or the repeat would compare answers with themselves.
    again = run([(RENDERINGS[SHIPPED_RENDERING](s), instructions, ordered(options), False) for s in SCENARIOS])
    total = len(answers) + len(rev) + len(again)

    text = report(args.model, res, rev, again, time.time() - started, total)
    (out_dir / "report.md").write_text(text, encoding="utf-8")
    (out_dir / "raw.json").write_text(json.dumps({" | ".join(k): v for k, v in res.items()}, indent=1))
    print(text.split("\n## Pairs,")[0])
    print(f"\nFull report: {out_dir / 'report.md'}")
    return 1 if any(a[0] == "ERR" for a in answers) else 0


if __name__ == "__main__":
    sys.exit(main())
