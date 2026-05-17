.PHONY: install run ui lint format clean clean-db

# ── Install dependencies ────────────────────────────────────────────────────
install:
	uv sync

# ── Add gradio (not yet in pyproject.toml) ─────────────────────────────────
add-gradio:
	uv add gradio

# ── Launch Gradio UI (primary entry point) ──────────────────────────────────
run:
	uv run python main.py

ui: run

# ── Lint ────────────────────────────────────────────────────────────────────
lint:
	uv run ruff check .

# ── Format ──────────────────────────────────────────────────────────────────
format:
	uv run ruff format .

# ── Clean cache ─────────────────────────────────────────────────────────────
clean:
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null; \
	find . -type f -name "*.pyc" -delete 2>/dev/null; \
	rm -rf .ruff_cache

# ── Delete ChromaDB vector store ────────────────────────────────────────────
clean-db:
	rm -rf ./chroma_db
