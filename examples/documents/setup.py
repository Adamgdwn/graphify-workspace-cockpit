"""Set up the fictional document walkthrough in a fresh checkout."""

import json
import os
from pathlib import Path

EXAMPLE = Path(__file__).resolve().parent
REPO = EXAMPLE.parents[1]


def main():
    state = REPO / (os.environ.get("STATE_DIR") or "workspace/state")
    roots = {"roots": [{"label": "harbor", "path": str(EXAMPLE / "library"), "mode": "metadata"}],
             "agent_logs": []}
    catalog = json.loads((EXAMPLE / "document-evidence.example.json").read_text(encoding="utf-8"))
    files = {"working-copy-roots.json": roots, "document-evidence.json": catalog}
    state.mkdir(parents=True, exist_ok=True)
    for name, expected in files.items():
        path = state / name
        if path.exists() and json.loads(path.read_text(encoding="utf-8")) != expected:
            raise SystemExit(f"{name} already contains a different configuration. Use a fresh checkout for this demo.")
    if (state / "business-documents.sqlite3").exists() and not (state / "working-copy-roots.json").exists():
        raise SystemExit("An existing document listing has no roots configuration. Use a fresh checkout for this demo.")
    for name, content in files.items():
        path = state / name
        if not path.exists():
            with path.open("x", encoding="utf-8") as output:
                json.dump(content, output, indent=2)
                output.write("\n")
    print("Harbor example configured. Run the verified document scan from the README.")


if __name__ == "__main__":
    main()
