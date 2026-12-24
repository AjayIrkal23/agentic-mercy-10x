"""The danger gate refuses a command that starts a server or a watcher: it never ends, takes the port of the app that the owner runs himself, and fills the memory.
Both sides are held here: a command that ends on its own must pass, because a refusal stops the work until he asks for the start."""
import importlib.util
import io
import json
import sys
import uuid
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))


@pytest.fixture(scope="module")
def gate(tmp_path_factory):
    spec = importlib.util.spec_from_file_location(f"dev_{uuid.uuid4().hex}", HOOKS / "dangerous-bash-gate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.STATE_DIR = tmp_path_factory.mktemp("state")
    return mod


def refused(gate, command, monkeypatch) -> bool:
    payload = {"tool_name": "Bash", "tool_input": {"command": command}, "session_id": f"d-{uuid.uuid4().hex}", "cwd": "/x/repo"}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    gate.main()
    answer = json.loads(out.getvalue() or "{}").get("hookSpecificOutput") or {}
    if answer.get("permissionDecision") != "deny":
        return False
    assert "starts a dev server" in answer["permissionDecisionReason"], answer["permissionDecisionReason"]
    return True


NEVER_END = [
    # scripts that watch
    "npm run watch", "pnpm watch", "yarn watch:css", "npm run test:watch", "npm run build:watch", "bun run watch", "npm --prefix web run watch",
    # watch flags
    "tsc -w", "npx tsc --noEmit --watch", "vue-tsc --watch", "tsc -b -w", "npm test -- --watch", "npm run build -- --watch", "npm run build -- -w",
    "jest --watchAll", "npx jest --watch", "rollup -c -w", "webpack --watch", "npx webpack -w", "esbuild a.ts --bundle --watch", "vite build --watch",
    "tsup src/index.ts --watch", "node --watch server.js", "node --watch-path=src server.js", "node --test --watch", "bun --watch index.ts",
    "bun test --watch", "sass --watch scss:css", "npx tailwindcss -i a.css -o b.css --watch", "mocha -w", "pnpm exec tsc -w", "yarn tsc --watch",
    # vitest watches unless it is told to run once
    "vitest", "npx vitest", "npx vitest src/a.test.ts", "vitest watch", "vitest --watch", "vitest dev", "yarn vitest", "pnpm vitest", "pnpm exec vitest",
    "bunx vitest", "npx -y vitest@3.2.4 --coverage", "npx vitest related src/a.ts", "CI=0 npx vitest", "cd web && npx vitest",
    # watchers by nature
    "nodemon server.js", "npx nodemon", "yarn nodemon app.js", "pnpm exec nodemon", "npm exec -- nodemon x.js", "tsx watch src/index.ts",
    "cargo watch -x test", "dotnet watch run", "ptw", "chokidar 'src/**' -c 'make'", "watchexec -e py pytest", "gulp watch", "turbo watch dev",
    "turbo run dev", "pnpm turbo dev",
    # servers
    "python manage.py runserver", "python3 manage.py runserver 0.0.0.0:8000", "./manage.py runserver", "django-admin runserver",
    "poetry run python manage.py runserver", "python -m django runserver", "streamlit run app.py", "python -m streamlit run app.py",
    "uv run streamlit run app.py", "webpack serve", "npx webpack serve --mode development", "npx webpack --mode development serve",
    "python -m uvicorn app:app", "python3 -m flask run", "uv run uvicorn app:app", "poetry run flask run", "pipenv run gunicorn app:app",
    "python3 -m http.server 8000", "ng serve", "npx ng serve --port 4300", "rails s", "bin/rails server", "bundle exec rails s", "php -S localhost:8000",
    "php artisan serve", "hugo server", "mkdocs serve", "jekyll serve", "fastapi dev app.py", "fastapi run app.py", "react-scripts start",
    "gatsby develop", "parcel index.html", "next", "next -p 3001", "pnpm vite", "yarn next dev", "bun run vite", "pnpm dlx serve dist",
    "npx --yes vite@6.0.0", "pnpm dlx serve@14 dist", "npx nodemon@3 x.js",  # a pinned version is the same program
    "cross-env NODE_ENV=development vite", "(cd web && npm run dev)", "nohup npm run dev &", "timeout 600 npm run watch",
    "bash -c 'npm run watch'", "tmux new -d 'python manage.py runserver'",
]

END_ON_THEIR_OWN = [
    "npm test", "npm run build", "pnpm run test:unit", "yarn lint", "npm run test:no-watch", "npm ci", "npm i -D vite nodemon", "pnpm add serve",
    "yarn why next", "bun test", "npm view vitest version",
    "tsc", "tsc --noEmit", "tsc -p . --noEmit", "npx tsc -b", "vue-tsc --noEmit", "webpack", "webpack --mode production", "npx webpack build",
    "rollup -c", "esbuild a.ts --bundle", "vite build", "npx vite -c vite.lib.config.ts build", "next build", "npm run build -w web",
    "npm -w web run build", "npm run test -- --watchAll=false", "npm test -- --watch=false", "jest --watchman=false", "jest -w 4",
    "npm test -- -w 2", "jest --watchAll false", "npx ng test --watch=false", "ng build", "node server.js --help", "node --test", "sass a.scss b.css",
    "npx tailwindcss -i a.css -o b.css", "parcel build index.html",
    "vitest run", "npx vitest run src/a.test.ts", "npx vitest --run", "npx -y vite@6.0.0 build", "npx vitest@3.2.4 run", "vitest src/a.test.ts --run", "npx vitest related src/a.ts --run",
    "npx vitest --watch=false", "vitest --no-watch", "vitest list", "vitest --version", "CI=1 npx vitest", "CI=true yarn vitest",
    "export CI=true && npx vitest", "pnpm exec vitest run", "yarn vitest run", "timeout 30 npm run watch",
    "python manage.py migrate", "python manage.py test", "django-admin makemigrations", "python -m pytest -q", "python build.py serve",
    "python3 -c 'print(1)'", "streamlit --version", "streamlit hello --help", "nodemon --help", "webpack serve --help", "cargo build", "cargo test",
    "dotnet build", "gulp build", "turbo run build", "turbo build", "rails db:migrate", "php artisan migrate", "php -l a.php", "hugo",
    "mkdocs build", "fastapi --version", "uv run pytest -q", "poetry run ruff check .", "bundle exec rspec",
    "gh pr checks 12 --watch", "gh run watch 5", "kubectl rollout status deploy/x --watch", "grep -w watch notes.txt", "wc -w a.txt",
    "git log -S watch", "echo 'npm run watch'", "git commit -m 'add the watch script'", "cat vite.config.ts", "which nodemon", "pkill -f nodemon",
]


@pytest.mark.parametrize("command", NEVER_END)
def test_a_server_or_watcher_is_refused(gate, monkeypatch, command):
    assert refused(gate, command, monkeypatch), command


@pytest.mark.parametrize("command", END_ON_THEIR_OWN)
def test_a_command_that_ends_passes(gate, monkeypatch, command):
    assert not refused(gate, command, monkeypatch), command


def test_a_long_line_of_runners_is_judged_at_once(gate):
    """Each runner is stepped over once: no copy of the rest of the line per step."""
    import time
    t0 = time.perf_counter()
    assert gate._dev_server_hit("uv run " * 7000 + "vite")
    assert gate._dev_server_hit("python -m " * 5000 + "pytest") is None
    assert time.perf_counter() - t0 < 2
