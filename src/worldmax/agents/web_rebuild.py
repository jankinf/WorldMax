"""Web rebuild bridge. Acknowledge only after locked preflight and archiving."""
import json
import sys

from worldmax.agents.pipeline import run
from worldmax.core.job import Job


def main():
    def acknowledge(result):
        print(json.dumps(result), flush=True)

    try:
        request = json.load(sys.stdin)
        if not isinstance(request, dict) or not request.get("revision"):
            raise ValueError("The project changed. Reopen the rebuild preview.")
        run(job=Job.open(sys.argv[1]), rebuild_request=request, on_rebuilt=acknowledge,
            report=lambda line: print(line, file=sys.stderr, flush=True))
    except Exception as exc:
        acknowledge({"ok": False, "error": str(exc)})
        sys.exit(1)


if __name__ == "__main__":
    main()
