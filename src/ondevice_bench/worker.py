"""Runs one candidate adapter in its own process.

It receives case inputs only, never references. Standard output carries the protocol, so anything the
adapter prints goes to standard error.
"""

import importlib.util
import json
import os
import sys
import time


def main() -> None:
    adapter, function = sys.argv[1], sys.argv[2]
    channel = os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n")
    os.dup2(2, 1)

    def send(message: dict) -> None:
        channel.write(json.dumps(message, ensure_ascii=False) + "\n")
        channel.flush()

    setup = json.loads(sys.stdin.readline())
    try:
        spec = importlib.util.spec_from_file_location("candidate_adapter", adapter)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        load = getattr(module, "load", None)
        state = load(setup["parameters"], setup["artifacts"], setup["seed"]) if load else setup["parameters"]
        predict = getattr(module, function)
    except Exception as error:
        send({"fatal": f"{type(error).__name__}: {error}"})
        return
    send({"ready": True})
    for line in sys.stdin:
        case_input = json.loads(line)
        start = time.perf_counter()
        try:
            output = predict(case_input, state)
            elapsed = (time.perf_counter() - start) * 1000
            send({"status": "abstain" if output is None else "ok", "output": output, "elapsed_ms": elapsed})
        except Exception as error:
            print(f"{type(error).__name__}: {error}", file=sys.stderr)
            elapsed = (time.perf_counter() - start) * 1000
            send({"status": "error", "output": None, "elapsed_ms": elapsed})


if __name__ == "__main__":
    main()
