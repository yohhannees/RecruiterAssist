from pathlib import Path
import os

from dotenv import load_dotenv

load_dotenv()


class Settings:
    def __init__(self) -> None:
        self.anthropic_api_key = os.getenv("ANTHROPIC_API_KEY")
        self.anthropic_model = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-6")
        self.db_path = Path(os.getenv("RECRUITERASSIST_DB_PATH", "data/recruiterassist.sqlite"))
        self.chroma_dir = Path(os.getenv("RECRUITERASSIST_CHROMA_DIR", "data/chroma"))
        self.embedding_provider = os.getenv("EMBEDDING_PROVIDER", "sentence-transformers")
        self.sentence_transformers_model = os.getenv(
            "SENTENCE_TRANSFORMERS_MODEL",
            "sentence-transformers/all-MiniLM-L6-v2",
        )

    @property
    def llm_available(self) -> bool:
        return bool(self.anthropic_api_key)

    def require_llm(self) -> None:
        """Raise a clear error early rather than crashing inside LangChain."""
        if not self.anthropic_api_key:
            raise EnvironmentError(
                "ANTHROPIC_API_KEY is not set. "
                "Add it to your .env file or set it as an environment variable."
            )


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
