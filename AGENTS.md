# AGENTS.md — AI_WarmWatch (暖守 · AI fall-detection monitor)

Two independent apps in one repo, no root manifest:

- `backend/` — Python FastAPI service (entrypoint `main.py`, app created via `controller.register_all_routes`)
- `safe-fall-frontend/` — Vue 3 + Vite + Element Plus (package name `warmwatch-frontend`, only manifest is its own `package.json`)
- `开发文档/` — Chinese dev docs; `开发文档/架构总结.md` has the architecture overview (may drift from code; verify against source)

## Commands

```bash
# Backend — MUST run with cwd = backend/ (imports are top-level, e.g. `from controller import ...`)
cd backend && uvicorn main:app --host 0.0.0.0 --port 8000

# Frontend — port 3000, proxies /api and /ws to 127.0.0.1:8000
cd safe-fall-frontend && npm run dev

# Backend deps (conda is the configured env manager, see .vscode/settings.json)
pip install -r backend/requirements.txt
```

There are no tests, no lint/typecheck config, and no CI. Verification = start backend + frontend and exercise the affected flow. Never hardcode `http://localhost:8000` in frontend code — use relative `/api`/`/ws` paths (Vite proxy handles routing; in production they're same-origin).

## Gotchas

- **ffmpeg path is hardcoded** to a machine-specific Windows path in `backend/streaming/buffer.py` (`FFMPEG_PATH`); override with the `FFMPEG_PATH` env var or clip export breaks.
- **Runtime config lives in SQLite, not env vars**: thresholds, Qwen API key, and alert webhooks are stored in the `config` table of the DB and edited via the frontend Settings page. Alert config is read once at startup (`controller/state.py`) — restart the backend after changing it.
- **DB path**: the live DB is `backend/data_management/data/warmwatch.db` (default path in `data_management/database.py`). `backend/data/warmwatch.db` is stale — don't edit or query it by mistake.
- **Shared state pattern**: all modules share mutable singletons via `controller/state.py` (`camera`, `buffer`, `ws_manager`, etc.). Import from there instead of instantiating your own; routes are registered per-domain in `controller/` via `controller/__init__.py`.
- **Clips** recorded on fall detection go to `backend/clips/` and are served at `GET /clips/{filename}` (`clips_controller.py`); uploads go to `backend/uploads/`.
- A real Qwen (DashScope) API key is committed in `backend/ai_judgment/qwen_client.py`. Don't add more secrets to source; treat this as a known issue.

## Repo hygiene

- No root `.gitignore`; `__pycache__/`, `.pyc`, and `.db` files are tracked in git. Don't rely on git status being clean — modified `.pyc`/`.db` entries are normal noise.
- Code comments, docs, and commit messages are in Chinese. Match that style.
