from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from recruiterassist.jd.library import JDLibrary
from recruiterassist.jd.parser import JDParser


def main() -> None:
    sample_path = ROOT / "data" / "samples" / "solidity_jd.md"
    db_path = ROOT / "data" / "recruiterassist.sqlite"
    jd_text = sample_path.read_text(encoding="utf-8")

    jd_id = "sample_solidity_ethereum_developer"
    library = JDLibrary(db_path, parser=JDParser(use_llm=False))

    existing = library.get_role(jd_id)
    if existing is None:
        job_description = library.add_from_text(
            jd_text,
            jd_id=jd_id,
        )
    else:
        parsed = library.parser.parse(jd_text)
        requirements = library.parser.to_requirements(parsed, jd_id=jd_id)
        library.replace_requirements(jd_id, requirements)
        job_description = library.get_role(jd_id)

    if job_description is None:
        raise RuntimeError("Sample JD could not be loaded after parsing.")

    output = {
        "jd_id": jd_id,
        "title": job_description.title,
        "requirements": [
            requirement.model_dump(mode="json")
            for requirement in job_description.requirements
        ],
    }
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
