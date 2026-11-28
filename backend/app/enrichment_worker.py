from __future__ import annotations

import sys

from .services.enrichment import read_state, run_enrichment, write_state


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python -m app.enrichment_worker PROJECT_ID", file=sys.stderr)
        return 2
    project_id = sys.argv[1]
    try:
        run_enrichment(project_id)
        return 0
    except Exception as exc:
        state = read_state(project_id)
        state.update({"status": "failed", "stage": "Enrichment failed", "error": str(exc)})
        write_state(project_id, state)
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
