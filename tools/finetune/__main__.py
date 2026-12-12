"""Entry point: python -m finetune generate|eval|compare|train|bench [args]; see docs/guides/fine-tuning.md."""

import importlib
import sys

# Imported lazily so that `generate` and `compare` run without loading torch.
COMMANDS = {
    "generate": "finetune.generate",
    "eval": "finetune.evaluate",
    "compare": "finetune.compare",
    "train": "finetune.train",
    "bench": "finetune.bench",
}


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print(f"usage: python -m finetune {'|'.join(COMMANDS)} [args]", file=sys.stderr)
        return 2
    return importlib.import_module(COMMANDS[sys.argv[1]]).main(sys.argv[2:])


if __name__ == "__main__":
    sys.exit(main())
