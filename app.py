"""
🌐 Flask Web Server - FREE AI Coding Chatbot
Now with 3 FREE AI models!
"""

from flask import Flask, request, jsonify, send_from_directory, Response
from flask_cors import CORS
from ai_engine import ask_groq, ask_deepseek, ask_mistral, smart_route, clear_memory, copilot_complete
import os
import json
import uuid
import subprocess
import tempfile
import io
import threading
import re
import time
import difflib
from pathlib import Path
from datetime import datetime, UTC

app = Flask(__name__, static_folder="static")
CORS(app)

# ── Simple File-based Session Storage ──
SESSIONS_FILE = "data/sessions.json"
SESSIONS_LOCK = threading.RLock()

if not os.path.exists("data"):
    os.makedirs("data")

if not os.path.exists(SESSIONS_FILE):
    with open(SESSIONS_FILE, "w") as f:
        json.dump({}, f)

PROJECT_CONTEXT_EXTS = {
    ".py", ".js", ".ts", ".tsx", ".jsx", ".json", ".md", ".html", ".css", ".yml", ".yaml", ".txt"
}
PROJECT_CONTEXT_SKIP_DIRS = {
    ".git", "venv", "__pycache__", "node_modules", ".vscode", ".idea"
}
PROJECT_CONTEXT_MAX_FILES = 5
PROJECT_CONTEXT_MAX_BYTES = 200_000
REPO_INDEX_TTL_SECONDS = 8
REPO_INDEX_LOCK = threading.RLock()
REPO_INDEX = {
    "last_scan": 0.0,
    "files": {}
}


def _tokenize_query(text):
    words = re.findall(r"[a-zA-Z_][a-zA-Z0-9_\-\.]{2,}", (text or "").lower())
    return [w for w in words if w not in {"this", "that", "with", "from", "into", "code", "file", "help", "please"}]


def _iter_project_files():
    for root, dirs, files in os.walk("."):
        dirs[:] = [d for d in dirs if d not in PROJECT_CONTEXT_SKIP_DIRS and not d.startswith(".")]
        for filename in files:
            ext = os.path.splitext(filename)[1].lower()
            if ext not in PROJECT_CONTEXT_EXTS:
                continue
            full = os.path.join(root, filename)
            try:
                size = os.path.getsize(full)
            except OSError:
                continue
            if size > PROJECT_CONTEXT_MAX_BYTES:
                continue
            rel = os.path.relpath(full, ".").replace("\\", "/")
            yield rel, full


def _refresh_repo_index(force=False):
    now = time.time()
    with REPO_INDEX_LOCK:
        if not force and (now - REPO_INDEX["last_scan"]) < REPO_INDEX_TTL_SECONDS:
            return REPO_INDEX

        existing = REPO_INDEX["files"]
        seen = set()

        for rel_path, full_path in _iter_project_files():
            seen.add(rel_path)
            try:
                stat = os.stat(full_path)
                sig = (stat.st_mtime_ns, stat.st_size)
            except OSError:
                continue

            prev = existing.get(rel_path)
            if prev and prev.get("sig") == sig:
                continue

            try:
                with open(full_path, "r", encoding="utf-8") as f:
                    content = f.read()
            except Exception:
                continue

            existing[rel_path] = {
                "sig": sig,
                "content": content,
                "content_lower": content.lower(),
            }

        removed = [p for p in existing.keys() if p not in seen]
        for p in removed:
            existing.pop(p, None)

        REPO_INDEX["last_scan"] = now
        return REPO_INDEX


def _sanitize_open_files(open_files):
    clean = set()
    for item in open_files or []:
        if not isinstance(item, str):
            continue
        normalized = item.replace("\\", "/").strip("/")
        if not normalized:
            continue
        clean.add(normalized)
        clean.add(os.path.basename(normalized))
    return clean


def _resolve_repo_path(filename):
    if not filename or not isinstance(filename, str):
        return None, "No filename provided"

    clean = filename.replace("\\", "/").strip()
    if not clean:
        return None, "No filename provided"
    if Path(clean).is_absolute():
        return None, "Absolute paths are not allowed"

    target = (Path(".") / Path(clean)).resolve()
    root = Path(".").resolve()

    try:
        target.relative_to(root)
    except ValueError:
        return None, "Path escapes workspace"

    rel = str(target.relative_to(root)).replace("\\", "/")
    top = rel.split("/")[0] if rel else ""
    if top in PROJECT_CONTEXT_SKIP_DIRS:
        return None, "Editing this directory is not allowed"

    return str(target), ""


def _score_file(rel_path, content_lower, keywords, active_file, open_files):
    score = 0
    basename = os.path.basename(rel_path)
    if active_file and basename == active_file:
        score += 16
    if basename in open_files or rel_path in open_files:
        score += 8
    if rel_path in open_files:
        score += 4

    if keywords:
        score += sum(2 for kw in keywords if kw in rel_path.lower())
        score += sum(content_lower.count(kw) for kw in keywords)

    return score


def _build_project_context(query, active_file="", open_files=None):
    open_files = _sanitize_open_files(open_files)
    keywords = _tokenize_query(query)
    scored = []

    repo = _refresh_repo_index()
    for rel_path, row in repo["files"].items():
        content = row["content"]
        content_lower = row["content_lower"]
        score = _score_file(rel_path, content_lower, keywords, active_file, open_files)
        if score <= 0 and not (active_file and os.path.basename(rel_path) == active_file):
            continue

        snippet = content
        if keywords:
            first_hit = min((content_lower.find(k) for k in keywords if k in content_lower), default=-1)
            if first_hit >= 0:
                start = max(0, first_hit - 700)
                end = min(len(content), first_hit + 1400)
                snippet = content[start:end]
        snippet = snippet[:2200].strip()
        scored.append((score, rel_path, snippet))

    if not scored:
        return ""

    scored.sort(key=lambda x: x[0], reverse=True)
    selected = scored[:PROJECT_CONTEXT_MAX_FILES]
    blocks = []
    for _, rel_path, snippet in selected:
        if not snippet:
            continue
        blocks.append(f"[File: {rel_path}]\n{snippet}")

    if not blocks:
        return ""

    return "\n\n".join(blocks)

def _backup_corrupt_sessions(raw_text):
    ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    backup_path = f"data/sessions.corrupt.{ts}.json"
    try:
        with open(backup_path, "w", encoding="utf-8") as bf:
            bf.write(raw_text)
    except Exception:
        pass

def _parse_sessions_text(raw_text):
    text = (raw_text or "").strip()
    if not text:
        return {}
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        # Try to salvage the first valid JSON object if file has trailing garbage.
        try:
            decoder = json.JSONDecoder()
            obj, _ = decoder.raw_decode(text)
            if isinstance(obj, dict):
                _backup_corrupt_sessions(raw_text)
                return obj
        except Exception:
            pass
    _backup_corrupt_sessions(raw_text)
    return {}

def load_sessions():
    with SESSIONS_LOCK:
        with open(SESSIONS_FILE, "r", encoding="utf-8") as f:
            raw = f.read()
        sessions = _parse_sessions_text(raw)
        # Self-heal: rewrite normalized valid JSON if corrupted or malformed.
        save_sessions(sessions)
        return sessions

def save_sessions(data):
    with SESSIONS_LOCK:
        normalized = data if isinstance(data, dict) else {}
        fd, tmp_path = tempfile.mkstemp(prefix="sessions_", suffix=".json", dir="data")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as tf:
                json.dump(normalized, tf, indent=4, ensure_ascii=False)
                tf.flush()
                os.fsync(tf.fileno())
            os.replace(tmp_path, SESSIONS_FILE)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)


@app.route("/")
def home():
    return send_from_directory("static", "index.html")


@app.route("/favicon.ico")
def favicon():
    # Inline SVG favicon — no external file needed
    svg = (
        "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'>"
        "<rect width='100' height='100' rx='20' fill='%236e40c9'/>"
        "<text y='.9em' font-size='80' x='10'>\U0001f916</text>"
        "</svg>"
    )
    return Response(svg, mimetype="image/svg+xml")


@app.route("/chat", methods=["POST"])
def chat():
    data = request.json or {}
    message = data.get("message", "").strip()
    mode = data.get("mode", "smart")
    include_project_context = bool(data.get("includeProjectContext", True))
    active_file = os.path.basename(data.get("activeFile", "") or "")
    open_files = data.get("openFiles", []) or []

    if not message:
        return jsonify({"error": "Please type a message!"}), 400

    if include_project_context:
        project_context = _build_project_context(message, active_file=active_file, open_files=open_files)
        if project_context:
            message = (
                "Project context (read-only snippets from local files):\n"
                f"{project_context}\n\n"
                "User request:\n"
                f"{message}"
            )

    try:
        if mode == "groq":
            return jsonify({"groq": ask_groq(message), "mode": "groq_only"})
        elif mode == "deepseek":
            return jsonify({"deepseek": ask_deepseek(message), "mode": "deepseek_only"})
        elif mode == "mistral":
            return jsonify({"mistral": ask_mistral(message), "mode": "mistral_only"})
        elif mode == "both":
            return jsonify({
                "groq": ask_groq(message),
                "deepseek": ask_deepseek(message),
                "mode": "both"
            })
        else:
            return jsonify(smart_route(message))

    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/complete", methods=["POST"])
def inline_complete():
    data = request.json or {}
    prefix = data.get("prefix", "")
    suffix = data.get("suffix", "")
    language = data.get("language", "")

    if not prefix.strip() and not suffix.strip():
        return jsonify({"error": "No completion context provided"}), 400

    try:
        completion = copilot_complete(prefix=prefix, suffix=suffix, language=language)
        return jsonify({"completion": completion or ""})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/diff_preview", methods=["POST"])
def diff_preview():
    data = request.json or {}
    filename = data.get("filename", "")
    new_code = data.get("new_code", "")

    target_path, err = _resolve_repo_path(filename)
    if err:
        return jsonify({"error": err}), 400

    if not os.path.exists(target_path):
        return jsonify({"error": f"File not found: {filename}"}), 404

    try:
        with open(target_path, "r", encoding="utf-8") as f:
            old_code = f.read()
    except Exception as e:
        return jsonify({"error": f"Failed to read file: {str(e)}"}), 500

    old_lines = old_code.splitlines(keepends=True)
    new_lines = (new_code or "").splitlines(keepends=True)
    diff = "".join(difflib.unified_diff(
        old_lines,
        new_lines,
        fromfile=filename,
        tofile=filename,
        lineterm=""
    ))

    return jsonify({
        "filename": filename,
        "diff": diff or "[No changes detected]",
        "changed": old_code != (new_code or "")
    })


@app.route("/apply_generated_patch", methods=["POST"])
def apply_generated_patch():
    data = request.json or {}
    filename = data.get("filename", "")
    new_code = data.get("new_code", "")

    target_path, err = _resolve_repo_path(filename)
    if err:
        return jsonify({"error": err}), 400

    if not os.path.exists(target_path):
        return jsonify({"error": f"File not found: {filename}"}), 404

    try:
        with open(target_path, "w", encoding="utf-8") as f:
            f.write(new_code or "")
        _refresh_repo_index(force=True)
        return jsonify({"status": "applied", "filename": filename})
    except Exception as e:
        return jsonify({"error": f"Failed to apply patch: {str(e)}"}), 500


@app.route("/clear", methods=["POST"])
def clear():
    return jsonify({"message": clear_memory()})


@app.route("/sessions", methods=["GET", "POST", "DELETE"])
def sessions_api():
    sessions = load_sessions()
    if request.method == "GET":
        sess_id = request.args.get("id")
        if sess_id:
            if sess_id in sessions:
                # Sync AI memory with this session
                from ai_engine import set_memory
                set_memory(sessions[sess_id].get("messages", []))
                return jsonify(sessions[sess_id])
            return jsonify({"error": "Session not found"}), 404
        # Return summary of sessions
        summary = [{"id": k, "title": v.get("title", "New Chat"), "updated": v.get("updated", "")} for k, v in sessions.items()]
        summary.sort(key=lambda x: x["updated"], reverse=True)
        return jsonify(summary)
    elif request.method == "POST":
        # Save or update a session
        data = request.json
        sess_id = data.get("id", str(uuid.uuid4()))
        sessions[sess_id] = {
            "title": data.get("title", f"Chat {sess_id[:6]}"),
            "messages": data.get("messages", []),
            "updated": data.get("updated", "")
        }
        save_sessions(sessions)
        return jsonify({"id": sess_id, "status": "saved"})
    elif request.method == "DELETE":
        data = request.json
        sess_id = data.get("id")
        if sess_id in sessions:
            del sessions[sess_id]
            save_sessions(sessions)
        return jsonify({"status": "deleted"})


@app.route("/action", methods=["POST"])
def code_action():
    data = request.json
    action_type = data.get("action")
    code = data.get("code", "")
    lang = data.get("lang", "plaintext")

    if action_type == "run":
        if lang not in ["python", "js", "javascript"]:
            return jsonify({"result": f"⚠️ Running {lang} is not supported directly yet."})
        
        try:
            if lang == "python":
                # Save to temp file and run securely (timeout 5s)
                with tempfile.NamedTemporaryFile(suffix=".py", delete=False) as f:
                    f.write(code.encode("utf-8"))
                    temp_name = f.name
                result = subprocess.run(["python", temp_name], capture_output=True, text=True, timeout=5)
                os.remove(temp_name)
                output = result.stdout if result.stdout else result.stderr
                return jsonify({"result": output if output else "Code executed successfully with no output."})
            
            elif lang in ["js", "javascript"]:
                with tempfile.NamedTemporaryFile(suffix=".js", delete=False) as f:
                    f.write(code.encode("utf-8"))
                    temp_name = f.name
                result = subprocess.run(["node", temp_name], capture_output=True, text=True, timeout=5)
                os.remove(temp_name)
                output = result.stdout if result.stdout else result.stderr
                return jsonify({"result": output if output else "Code executed successfully with no output."})
        except subprocess.TimeoutExpired:
            return jsonify({"result": "⚠️ Execution timed out (5s limit)."})
        except Exception as e:
            return jsonify({"result": f"⚠️ Execution error: {str(e)}"})

    # For other AI actions, generate a prompt and use Groq
    prompts = {
        "explain": f"Explain the following {lang} code clearly and concisely:\n\n```{lang}\n{code}\n```",
        "tests": f"Write unit tests for the following {lang} code:\n\n```{lang}\n{code}\n```",
        "suggest": f"Review and suggest improvements (performance, security, readability) for this {lang} code:\n\n```{lang}\n{code}\n```",
        "pr": f"Draft a comprehensive Pull Request description for this {lang} code. Include a clear Title, Description of changes, and any testing notes:\n\n```{lang}\n{code}\n```"
    }

    if action_type in prompts:
        reply = ask_groq(prompts[action_type])
        return jsonify({"result": reply})

    return jsonify({"error": "Unknown action"}), 400


@app.route("/save", methods=["POST"])
def save_file():
    data = request.json
    filename = data.get("filename", "snippet.txt")
    code = data.get("code", "")
    
    # Simple sanitization
    filename = os.path.basename(filename)
    if not filename:
        filename = "snippet.txt"
        
    workspace_dir = "workspace"
    if not os.path.exists(workspace_dir):
        os.makedirs(workspace_dir)
        
    filepath = os.path.join(workspace_dir, filename)
    try:
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(code)
        return jsonify({"message": f"Successfully saved to {filepath}"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/workspace", methods=["GET", "DELETE"])
def workspace_api():
    workspace_dir = "workspace"
    if not os.path.exists(workspace_dir):
        os.makedirs(workspace_dir)

    if request.method == "GET":
        files = []
        for f in os.listdir(workspace_dir):
            path = os.path.join(workspace_dir, f)
            if os.path.isfile(path):
                files.append({
                    "name": f,
                    "size": os.path.getsize(path),
                    "ext": f.split(".")[-1] if "." in f else "txt"
                })
        return jsonify(files)
    
    elif request.method == "DELETE":
        data = request.json
        filename = os.path.basename(data.get("filename", ""))
        if not filename:
            return jsonify({"error": "No filename provided"}), 400
        
        filepath = os.path.join(workspace_dir, filename)
        if os.path.exists(filepath):
            os.remove(filepath)
            return jsonify({"status": "deleted"})
        return jsonify({"error": "File not found"}), 404


@app.route("/read", methods=["POST"])
def read_file():
    data = request.json
    filename = os.path.basename(data.get("filename", ""))
    workspace_dir = "workspace"
    filepath = os.path.join(workspace_dir, filename)
    
    if os.path.exists(filepath):
        with open(filepath, "r", encoding="utf-8") as f:
            code = f.read()
        return jsonify({"code": code})
    return jsonify({"error": "File not found"}), 404


@app.route("/extract_pdf", methods=["POST"])
def extract_pdf():
    if "file" not in request.files:
        return jsonify({"error": "No PDF file provided"}), 400

    uploaded = request.files["file"]
    if not uploaded or not uploaded.filename:
        return jsonify({"error": "Invalid PDF upload"}), 400

    max_pages_raw = request.form.get("max_pages", "3")
    try:
        max_pages = max(1, min(int(max_pages_raw), 10))
    except ValueError:
        max_pages = 3

    try:
        import pypdf
    except Exception:
        return jsonify({
            "error": "Server PDF parser is not installed. Run: pip install pypdf"
        }), 501

    try:
        pdf_bytes = uploaded.read()
        reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
        chunks = []
        pages_to_read = min(len(reader.pages), max_pages)

        for i in range(pages_to_read):
            text = (reader.pages[i].extract_text() or "").strip()
            if text:
                chunks.append(f"[PDF Page {i + 1}]\n{text}")

        if not chunks:
            return jsonify({
                "text": "[No selectable text found in this PDF. It may be scanned/image-only.]",
                "status": "no_text"
            })

        return jsonify({
            "text": "\n\n".join(chunks),
            "status": "ok"
        })
    except Exception as e:
        return jsonify({"error": f"Server PDF parse failed: {str(e)}"}), 500


if __name__ == "__main__":
    print("\n" + "="*55)
    print("[BOT] FREE AI Coding Chatbot is starting...")
    print("[*] Groq     -> Llama 3.3 70B  (Ultra Fast)")
    print("[*] DeepSeek -> R1             (Best Reasoning)")
    print("[*] Mistral  -> 7B Instruct    (Fast Generation)")
    print("[*] Open browser: http://localhost:5000")
    print("="*55 + "\n")
    app.run(debug=True, port=5000)
