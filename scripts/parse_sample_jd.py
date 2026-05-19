from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from recruiterassist.db.repository import JDRepository
from recruiterassist.jd.parser import JDParser


def main() -> None:
    sample_path = ROOT / "data" / "samples" / "solidity_jd.md"
    db_path = ROOT / "data" / "recruiterassist.sqlite"
    jd_text = sample_path.read_text(encoding="utf-8")

    parser = JDParser(use_llm=False)
    parsed = parser.parse(jd_text)
    jd_id = "sample_solidity_ethereum_developer"
    requirements = parser.parse_requirements(jd_text, jd_id=jd_id)

    repository = JDRepository(db_path)
    existing = repository.get_job_description(jd_id)
    if existing is None:
        repository.add_job_description(
            jd_id=jd_id,
            title=parsed.title,
            raw_text=jd_text,
            requirements=requirements,
        )
    else:
        repository.replace_requirements(jd_id, requirements)

    output = {
        "jd_id": jd_id,
        "title": parsed.title,
        "requirements": [
            requirement.model_dump(mode="json")
            for requirement in requirements
        ],
    }
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
