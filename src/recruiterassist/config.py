from pathlib import Path
import os


class Settings:
    def __init__(self) -> None:
        self.anthropic_api_key = os.getenv("ANTHROPIC_API_KEY")
        self.anthropic_model = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-20250514")
        self.db_path = Path(os.getenv("RECRUITERASSIST_DB_PATH", "data/recruiterassist.sqlite"))
        self.chroma_dir = Path(os.getenv("RECRUITERASSIST_CHROMA_DIR", "data/chroma"))
        self.embedding_provider = os.getenv("EMBEDDING_PROVIDER", "sentence-transformers")
        self.sentence_transformers_model = os.getenv(
            "SENTENCE_TRANSFORMERS_MODEL",
            "sentence-transformers/all-MiniLM-L6-v2",
        )


def get_settings() -> Settings:
    return Settings()
