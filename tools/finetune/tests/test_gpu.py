"""Integration tests against the real checkpoint at /opt/model; they need the harness image and a CUDA GPU."""

import gc
import json
from pathlib import Path

import pytest

torch = pytest.importorskip("torch")
laya = pytest.importorskip("laya")

from laya.agent import _verify_compatibility  # noqa: E402
from safetensors.torch import load_file  # noqa: E402

from finetune import bench, checkpoint, evaluate, question, train  # noqa: E402
from finetune.generate import Config, generate, read_jsonl, write_jsonl  # noqa: E402
from finetune.handset import CASES  # noqa: E402
from finetune.question import LEGACY, SHIPPED, Descriptions  # noqa: E402

BASE = Path("/opt/model")
pytestmark = [
    pytest.mark.gpu,
    pytest.mark.skipif(
        not (torch.cuda.is_available() and BASE.exists()),
        reason="needs CUDA and /opt/model",
    ),
]


@pytest.fixture
def free_gpu():
    yield
    gc.collect()
    torch.cuda.empty_cache()


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    out = tmp_path_factory.mktemp("data")
    for split, examples in generate(Config(seed=3, train=48, val=24, test=24)).items():
        write_jsonl(out / f"{split}.jsonl", examples)
    return out


@pytest.fixture(scope="module")
def overfit_data(tmp_path_factory, data):
    """Validation on the training examples themselves, so that a few steps reliably beat the base."""
    out = tmp_path_factory.mktemp("overfit")
    train_examples = read_jsonl(data / "train.jsonl")[:24]
    write_jsonl(out / "train.jsonl", train_examples)
    write_jsonl(out / "val.jsonl", train_examples)
    return out


@pytest.fixture(scope="module")
def agent():
    a = evaluate.load_agent(BASE, "cuda")
    yield a
    del a
    gc.collect()
    torch.cuda.empty_cache()


def test_base_loads_on_gpu_and_answers(agent):
    assert agent.device.type == "cuda"
    choice, probs, confidence = evaluate.ask(agent, CASES[0].scenario.render())
    assert choice in SHIPPED.names
    assert list(probs) == list(SHIPPED.names)
    assert sum(probs.values()) == pytest.approx(1, abs=1e-3) and 0 <= confidence <= 1
    _, reversed_probs, _ = evaluate.ask(
        agent, CASES[0].scenario.render(), LEGACY, reverse=True
    )
    assert list(reversed_probs) == list(reversed(LEGACY.names))


def test_item_label_points_at_the_true_option(agent):
    mcfg = json.loads((BASE / "rl_agent_config.json").read_text())
    cases = [(LEGACY, o) for o in ([0, 1, 2], [2, 0, 1], [1, 2, 0])] + [
        (SHIPPED, [3, 1, 0, 2])
    ]
    for options, order in cases:
        for label in options.names:
            for variant in Descriptions:
                item = train.build_item(
                    agent.tok, mcfg, "Task: none.", label, options, order, variant
                )
                assert len(item["markers"]) == len(options.names)
                marker = item["markers"][item["label"]]
                # The marker is followed by " <name>: <description>".
                after = agent.tok.decode(item["ids"][marker + 1 : marker + 4]).strip()
                assert after.startswith(label), (order, label, after)


def test_shipped_options_fit_the_head_untruncated(agent):
    # build_sequence cuts each option at 48 tokens; a cut description loses the condition after the colon.
    for name in SHIPPED.names:
        text = " " + name + ": " + question.OPTIONS[name]
        assert len(agent.tok(text, add_special_tokens=False)["input_ids"]) < 48, name


def test_eval_and_bench_run(agent, data, tmp_path, capsys):
    out = tmp_path / "eval"
    assert (
        evaluate.main(
            [
                "--name",
                "t",
                "--data",
                str(data / "test.jsonl"),
                "--limit",
                "6",
                "--out",
                str(out),
            ]
        )
        == 0
    )
    report = json.loads((out / "t" / "report.json").read_text())
    assert report["sets"]["hand-labelled, shipped options"]["n"] == len(CASES)
    assert report["sets"]["generated (test.jsonl), shipped options"]["n"] == 6
    assert report["sets"]["hand-labelled, legacy options"]["options"] == list(LEGACY.names)
    assert report["hold_out"] == []
    assert (
        evaluate.main(
            ["--name", "h", "--data", str(tmp_path / "none.jsonl"), "--out", str(out)]
        )
        == 0
    )
    lat = bench.latency(agent, requests=10, warmup=2)
    assert 0 < lat["p50_ms"] <= lat["p95_ms"]
    assert (
        evaluate.default_name(BASE) == "base"
        and evaluate.default_name(Path("x/run1")) == "run1"
    )


def test_few_steps_lower_the_loss(data, free_gpu):
    torch.manual_seed(0)
    a = evaluate.load_agent(BASE, "cuda")
    mcfg = json.loads((BASE / "rl_agent_config.json").read_text())
    examples = read_jsonl(data / "train.jsonl")[:16]
    items = [
        train.build_item(a.tok, mcfg, ex.state, ex.label, SHIPPED, [2, 0, 3, 1])
        for ex in examples
    ]
    batch = next(train.batches(items, 16, a.tok.pad_token_id))
    optimizer = torch.optim.AdamW(train.param_groups(a.model, 2e-5, 1e-4, 0.0))
    act_before = {k: v.clone() for k, v in a.model.act_head.state_dict().items()}
    temperature = a.model.temperature.clone()
    a.model.eval()
    with torch.no_grad():
        before, _ = train.forward_loss(a.model, batch, a.device)
    a.model.train()
    for _ in range(8):
        loss, _ = train.forward_loss(a.model, batch, a.device)
        optimizer.zero_grad()
        loss.backward()
        optimizer.step()
    a.model.eval()
    with torch.no_grad():
        after, _ = train.forward_loss(a.model, batch, a.device)
    assert after.item() < before.item()
    assert all(
        torch.equal(v, a.model.act_head.state_dict()[k]) for k, v in act_before.items()
    )
    assert torch.equal(temperature, a.model.temperature)


def test_train_round_trips_through_laya(overfit_data, tmp_path, free_gpu):
    args = ["--name", "tiny", "--data", str(overfit_data), "--out", str(tmp_path / "ckpt"),
            "--logs", str(tmp_path / "logs"), "--epochs", "2", "--batch-size", "8",
            "--lr-encoder", "2e-5", "--lr-head", "2e-4"]  # fmt: skip
    assert train.main(args) == 0
    out = tmp_path / "ckpt" / "tiny"
    log = [
        json.loads(line)
        for line in (tmp_path / "logs" / "tiny.jsonl").read_text().splitlines()
    ]
    best = [r for r in log if r.get("best")]
    assert log[0]["epoch"] == 0 and best and best[-1]["val_accuracy"] > log[0]["val_accuracy"]

    assert checkpoint.tensor_layout(
        out / checkpoint.WEIGHTS
    ) == checkpoint.tensor_layout(BASE / checkpoint.WEIGHTS)
    # Readable by the Laya image's own user when mounted.
    assert all(p.stat().st_mode & 0o004 for p in out.rglob("*") if p.is_file())
    cfg_out = json.loads((out / checkpoint.CONFIG).read_text())
    cfg_base = json.loads((BASE / checkpoint.CONFIG).read_text())
    assert {k: v for k, v in cfg_out.items() if k != "training"} == {
        k: v for k, v in cfg_base.items() if k != "training"
    }
    assert (
        cfg_out["training"]["fine_tuned_from_checkpoint"] is True
        and cfg_out["training"]["updates"] == best[-1]["step"]
    )
    for d in checkpoint.COPIED_DIRS:
        assert sorted(p.name for p in (out / d).iterdir()) == sorted(
            p.name for p in (BASE / d).iterdir()
        )

    tuned = laya.load(str(out), device="cuda")
    _verify_compatibility(
        tuned.model, tuned.cfg, load_file(str(out / checkpoint.WEIGHTS)), str(out)
    )
    answer = tuned.predict(CASES[0].scenario.render(), question.service_questions())[
        "answers"
    ]["choice"]
    assert answer["choice"] in SHIPPED.names
    base_weights = load_file(str(BASE / checkpoint.WEIGHTS))
    tuned_weights = load_file(str(out / checkpoint.WEIGHTS))
    assert torch.equal(
        base_weights["act_head.0.weight"], tuned_weights["act_head.0.weight"]
    )
    assert torch.equal(base_weights["temperature"], tuned_weights["temperature"])
    assert not torch.equal(
        base_weights["scorer.3.weight"], tuned_weights["scorer.3.weight"]
    )


def test_no_checkpoint_when_no_epoch_beats_the_base(data, tmp_path, free_gpu, capsys):
    # At learning rate 0 the weights stay the base's, so no epoch can beat the epoch-0 validation.
    args = ["--name", "flat", "--data", str(data), "--out", str(tmp_path / "ckpt"), "--logs", str(tmp_path / "logs"),
            "--epochs", "1", "--batch-size", "8", "--limit", "16", "--lr-encoder", "0", "--lr-head", "0"]  # fmt: skip
    assert train.main(args) == 1
    assert not (tmp_path / "ckpt" / "flat").exists()
    assert "no epoch beat the base" in capsys.readouterr().err
    log = [json.loads(line) for line in (tmp_path / "logs" / "flat.jsonl").read_text().splitlines()]
    assert log[-1]["best"] is False


def test_save_rejects_a_different_model(tmp_path):
    with pytest.raises(ValueError):
        checkpoint.save(torch.nn.Linear(2, 2), BASE, tmp_path / "x", {})


def test_bench_writes_results(tmp_path, free_gpu):
    args = [
        "--requests",
        "4",
        "--steps",
        "2",
        "--warmup",
        "1",
        "--batch-size",
        "4",
        "--out",
        str(tmp_path),
    ]
    assert bench.main(args) == 0
    result = json.loads((tmp_path / "base.json").read_text())
    assert result["train"]["examples_per_s"] > 0 and result["train"]["batch_size"] == 4
    assert 0 < result["latency"]["p50_ms"] <= result["latency"]["p95_ms"]
    assert "Decision latency" in (tmp_path / "base.md").read_text()


@pytest.mark.parametrize("bad", [dict(epochs=0), dict(warmup=1.0)])
def test_train_config_validation(bad):
    with pytest.raises(ValueError):
        train.TrainConfig(name="x", **bad)


def test_schedule():
    assert train.schedule(0, 100, 10) == pytest.approx(0.1)
    assert train.schedule(10, 100, 10) == pytest.approx(1.0)
    assert train.schedule(100, 100, 10) == pytest.approx(0.0)


def test_hold_out_training_records_it_and_never_validates_on_it(overfit_data, tmp_path, free_gpu):
    args = ["--name", "held", "--data", str(overfit_data), "--out", str(tmp_path / "ckpt"),
            "--logs", str(tmp_path / "logs"), "--epochs", "1", "--batch-size", "8",
            "--lr-encoder", "2e-5", "--lr-head", "2e-4", "--hold-out", "cover"]  # fmt: skip
    train.main(args)
    log = [json.loads(line) for line in (tmp_path / "logs" / "held.jsonl").read_text().splitlines()]
    assert "cover" not in log[0]["val_per_class"]
    out = tmp_path / "ckpt" / "held"
    if out.exists():
        assert evaluate.held_out(out) == ("cover",)
    assert evaluate.held_out(BASE) == ()


@pytest.mark.parametrize("bad", [dict(hold_out=("smoke",)), dict(full_set_share=2.0)])
def test_train_config_rejects_bad_augment(bad):
    with pytest.raises(ValueError):
        train.TrainConfig(name="x", **bad)
