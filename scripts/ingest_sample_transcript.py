from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from recruiterassist.sources.transcript import TranscriptSource


def main() -> None:
    source = TranscriptSource(path=ROOT / "data" / "samples" / "solidity_transcript.txt")
    chunks = source.extract(candidate_id="sample_candidate_maya")
    print(json.dumps([chunk.model_dump(mode="json") for chunk in chunks], indent=2))


if __name__ == "__main__":
    main()
