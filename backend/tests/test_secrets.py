"""A chave da Anthropic só existe no ambiente: nunca no repositório nem no frontend."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKIP = {".git", "node_modules", ".venv", "dist", "__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache"}
KEY = re.compile(r"sk-ant-[A-Za-z0-9_-]{8,}|\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{24,}")


def _files(*roots: str):  # type: ignore[no-untyped-def]
    for r in roots:
        for f in (ROOT / r).rglob("*") if (ROOT / r).is_dir() else [ROOT / r]:
            if f.is_file() and not (set(f.parts) & SKIP) and f.suffix in {
                ".py", ".ts", ".tsx", ".md", ".yml", ".yaml", ".json", ".toml", ".example", ".html", ".css", ""
            }:
                yield f


def test_no_anthropic_key_literal_in_repo() -> None:
    hits = [str(f) for f in _files(".") if f.name != "test_secrets.py" and KEY.search(f.read_text(errors="ignore"))]
    assert hits == []


def test_frontend_source_never_references_the_key() -> None:
    hits = [str(f) for f in _files("frontend/src", "frontend/index.html", "frontend/vite.config.ts") if "test" not in f.parts and ".test." not in f.name
            if re.search(r"ANTHROPIC|OPENAI|sk-ant|\bsk-proj|api\.anthropic\.com|api\.openai\.com", f.read_text(errors="ignore"))]
    assert hits == []


def test_env_example_has_placeholder_only() -> None:
    txt = (ROOT / ".env.example").read_text()
    assert re.search(r"^ANTHROPIC_API_KEY=\s*(#.*)?$", txt, re.MULTILINE)


def test_env_example_openai_key_is_blank_and_provider_defaults_to_anthropic() -> None:
    txt = (ROOT / ".env.example").read_text()
    assert re.search(r"^OPENAI_API_KEY=\s*(#.*)?$", txt, re.MULTILINE)
    assert re.search(r"^AI_PROVIDER=anthropic\b", txt, re.MULTILINE)


def test_dotenv_is_gitignored() -> None:
    assert re.search(r"^\.env$", (ROOT / ".gitignore").read_text(), re.MULTILINE)
