"""
ui/app.py
0xSolver Web UI — Flask + Socket.IO server.
Run from project root: python ui/app.py
Or via root app.py: python app.py serve
"""

import os
import sys
import uuid
import tempfile
from pathlib import Path

# Ensure project root is on sys.path when run standalone
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import yaml
from flask import Flask, render_template, request, jsonify, send_from_directory
from flask_socketio import SocketIO, emit

# ── App factory ───────────────────────────────────────────────────────────────

def create_app(config_path: str = None) -> tuple:
    """Return (Flask app, SocketIO instance)."""
    config_path = config_path or str(ROOT / "config.yaml")

    with open(config_path, "r") as f:
        cfg = yaml.safe_load(f)

    server_cfg = cfg.get("server", {})

    app = Flask(
        __name__,
        template_folder=str(ROOT / "ui" / "templates"),
        static_folder=str(ROOT / "ui" / "static"),
    )
    app.config["SECRET_KEY"] = server_cfg.get("secret_key", "0xsolver-secret")
    app.config["MAX_CONTENT_LENGTH"] = 64 * 1024 * 1024  # 64 MB max upload

    socketio = SocketIO(
        app,
        cors_allowed_origins="*",
        async_mode="threading",
        logger=False,
        engineio_logger=False,
        ping_timeout=60,
        ping_interval=25,
    )

    # Temp upload dir
    upload_dir = ROOT / "data" / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    # In-memory session store {sid: {status, result, category}}
    sessions: dict = {}

    # ── Routes ────────────────────────────────────────────────────────────────

    @app.route("/")
    def index():
        return render_template("index.html")

    @app.route("/history")
    def history():
        solved = [
            {"sid": sid, **s}
            for sid, s in sessions.items()
            if s.get("status") == "done"
        ]
        return render_template("history.html", sessions=solved)

    @app.route("/settings")
    def settings():
        return render_template("settings.html", config=cfg)

    @app.route("/result/<session_id>")
    def result(session_id):
        data = sessions.get(session_id, {})
        return render_template("result.html", result=data.get("result", {}), sid=session_id)

    @app.route("/api/status")
    def api_status():
        """Health check — returns Ollama status + active model + GPU info."""
        from agent.llm import OllamaLLM
        llm = OllamaLLM(
            primary_model=cfg["model"]["primary"],
            fallback_model=cfg["model"]["fallback"],
            ollama_url=cfg["model"]["ollama_url"],
            gpu_config=cfg.get("gpu", {}),
        )
        ollama_ok = llm.check_ollama()
        models = llm.list_models() if ollama_ok else []
        return jsonify({
            "ollama": ollama_ok,
            "models": models,
            "primary": cfg["model"]["primary"],
            "fallback": cfg["model"]["fallback"],
            "gpu": llm.gpu_summary(),
        })

    @app.route("/api/solve", methods=["POST"])
    def api_solve():
        """REST endpoint for file-upload solves (non-streaming)."""
        from agent.agent import CTFAgent

        challenge = request.form.get("challenge", "") or (request.json or {}).get("challenge", "")
        url = request.form.get("url") or (request.json or {}).get("url")
        category = request.form.get("category") or (request.json or {}).get("category")
        sid = request.form.get("session_id", str(uuid.uuid4()))

        # Handle file upload
        file_path = None
        if "file" in request.files and request.files["file"].filename:
            f = request.files["file"]
            safe_name = Path(f.filename).name
            dest = upload_dir / f"{sid}_{safe_name}"
            f.save(str(dest))
            file_path = str(dest)

        if not challenge and not file_path and not url:
            return jsonify({"error": "Provide challenge text, file, or URL"}), 400

        sessions[sid] = {"status": "running"}

        def stream_cb(text):
            socketio.emit("stream", {"text": text, "sid": sid})

        agent = CTFAgent(
            config_path=config_path,
            verbose=False,
            stream_callback=stream_cb,
        )
        result_data = agent.solve(
            challenge=challenge,
            file_path=file_path,
            url=url,
            category=category,
        )

        sessions[sid] = {"status": "done", "result": result_data}
        socketio.emit("done", {**result_data, "sid": sid})
        return jsonify({**result_data, "sid": sid})

    @app.route("/api/config", methods=["GET", "POST"])
    def api_config():
        """GET/POST agent config (model, timeouts, etc.)."""
        nonlocal cfg
        if request.method == "POST":
            updates = request.json or {}
            # Only allow safe keys
            if "model" in updates:
                cfg["model"].update(updates["model"])
            if "agent" in updates:
                cfg["agent"].update(updates["agent"])
            if "gpu" in updates:
                cfg.setdefault("gpu", {}).update(updates["gpu"])
            with open(config_path, "w") as fw:
                yaml.dump(cfg, fw, default_flow_style=False)
            return jsonify({"status": "saved"})
        return jsonify(cfg)

    # ── Socket.IO events ──────────────────────────────────────────────────────

    # Track active solve threads {sid: threading.Event}
    _abort_flags: dict = {}

    @socketio.on("connect")
    def on_connect():
        emit("connected", {"status": "ok", "sid": request.sid})

    @socketio.on("disconnect")
    def on_disconnect():
        sid = request.sid
        if sid in _abort_flags:
            _abort_flags[sid].set()
        sessions.pop(sid, None)

    @socketio.on("solve")
    def on_solve(data):
        """
        Streaming solve over WebSocket.
        Runs agent in a background daemon thread so this handler returns
        immediately and SocketIO can flush stream emits to the client.
        """
        import threading
        from agent.agent import CTFAgent

        sid = request.sid
        challenge = data.get("challenge", "")
        url = data.get("url")
        category = data.get("category") or None
        file_path = data.get("file_path")

        # Cancel any previous solve for this client
        if sid in _abort_flags:
            _abort_flags[sid].set()

        abort_event = threading.Event()
        _abort_flags[sid] = abort_event

        sessions[sid] = {"status": "running"}
        socketio.emit("status", {"status": "running"}, room=sid)

        def run_agent():
            def stream_cb(text):
                if abort_event.is_set():
                    raise InterruptedError("Solve aborted by client.")
                socketio.emit("stream", {"text": text}, room=sid)

            agent = CTFAgent(
                config_path=config_path,
                verbose=False,
                stream_callback=stream_cb,
            )

            try:
                result_data = agent.solve(
                    challenge=challenge,
                    file_path=file_path,
                    url=url,
                    category=category,
                )
            except InterruptedError:
                result_data = {
                    "flag": None, "iterations": 0, "trace": [],
                    "error": "Aborted by user.",
                    "category": category or "unknown",
                }
            except Exception as exc:
                result_data = {
                    "flag": None, "iterations": 0, "trace": [],
                    "error": str(exc),
                    "category": category or "unknown",
                }
            finally:
                _abort_flags.pop(sid, None)

            sessions[sid] = {"status": "done", "result": result_data}
            socketio.emit("done", result_data, room=sid)

        t = threading.Thread(target=run_agent, daemon=True, name=f"solve-{sid[:8]}")
        t.start()

    @socketio.on("abort")
    def on_abort():
        """Signal the running solve thread to stop at the next token."""
        sid = request.sid
        if sid in _abort_flags:
            _abort_flags[sid].set()
        socketio.emit("status", {"status": "aborted"}, room=sid)

    return app, socketio


# ── Standalone entry ──────────────────────────────────────────────────────────

if __name__ == "__main__":
    app, socketio = create_app()
    port = int(os.environ.get("PORT", 5000))
    host = os.environ.get("HOST", "0.0.0.0")
    print(f"[0xSolver] Starting at http://{host}:{port}")
    socketio.run(app, host=host, port=port, debug=False, allow_unsafe_werkzeug=True)
