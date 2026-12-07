from pathlib import Path

PROMPT_DIR = Path(__file__).parent


def load_prompt(version: str) -> str:
    path = PROMPT_DIR / f"{version}.md"
    if not path.exists():
        raise FileNotFoundError(f"prompt version {version} not found in {PROMPT_DIR}")
    return path.read_text(encoding="utf-8").strip()
