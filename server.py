import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from flask import Flask, request, Response, jsonify, send_file
import mimetypes

app = Flask(__name__)

# Корневая директория хранилища (абсолютный путь)
STORAGE_ROOT = Path("./storage").resolve()
STORAGE_ROOT.mkdir(exist_ok=True)


def resolve_path(url_path: str):
    """Преобразует URL-путь в абсолютный Path.
    Возвращает None при попытке directory traversal."""
    clean = url_path.lstrip("/")
    resolved = (STORAGE_ROOT / clean).resolve()
    if not str(resolved).startswith(str(STORAGE_ROOT)):
        return None
    return resolved


def format_datetime(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime(
        "%a, %d %b %Y %H:%M:%S GMT"
    )


# PUT — загрузка файла или копирование (заголовок X-Copy-From)
@app.route("/<path:file_path>", methods=["PUT"])
def put_file(file_path):
    target = resolve_path(file_path)
    if target is None:
        return jsonify({"error": "Forbidden path"}), 403

    copy_from = request.headers.get("X-Copy-From")

    if copy_from:
        #Копирование файла
        source = resolve_path(copy_from)
        if source is None:
            return jsonify({"error": "Forbidden source path"}), 403
        if not source.exists():
            return jsonify({"error": "Source file not found"}), 404
        if not source.is_file():
            return jsonify({"error": "Source is not a file"}), 400
        target.parent.mkdir(parents=True, exist_ok=True)
        created = not target.exists()
        shutil.copy2(source, target)
        return Response(status=201 if created else 200)
    else:
        #Загрузка из тела запроса
        target.parent.mkdir(parents=True, exist_ok=True)
        created = not target.exists()
        target.write_bytes(request.get_data())
        return Response(status=201 if created else 200)


# GET — файл или листинг каталога (JSON)
@app.route("/", methods=["GET"])
@app.route("/<path:file_path>", methods=["GET"])
def get_resource(file_path=""):
    target = resolve_path(file_path)
    if target is None:
        return jsonify({"error": "Forbidden path"}), 403
    if not target.exists():
        return jsonify({"error": "Not found"}), 404

    if target.is_dir():
        entries = []
        for entry in sorted(target.iterdir()):
            stat = entry.stat()
            entries.append({
                "name": entry.name,
                "type": "directory" if entry.is_dir() else "file",
                "size": stat.st_size if entry.is_file() else None,
                "last_modified": format_datetime(stat.st_mtime),
                "path": "/" + str(entry.relative_to(STORAGE_ROOT)).replace(os.sep, "/"),
            })
        rel = "/" + str(target.relative_to(STORAGE_ROOT)).replace(os.sep, "/") \
              if target != STORAGE_ROOT else "/"
        return jsonify({"path": rel, "entries": entries, "count": len(entries)})
    else:
        mime, _ = mimetypes.guess_type(str(target))
        return send_file(target, mimetype=mime or "application/octet-stream")


# HEAD — метаданные файла без тела
@app.route("/", methods=["HEAD"])
@app.route("/<path:file_path>", methods=["HEAD"])
def head_resource(file_path=""):
    target = resolve_path(file_path)
    if target is None:
        return Response(status=403)
    if not target.exists():
        return Response(status=404)
    if not target.is_file():
        return Response(status=400)

    stat = target.stat()
    mime, _ = mimetypes.guess_type(str(target))
    resp = Response(status=200)
    resp.headers["Content-Length"] = str(stat.st_size)
    resp.headers["Last-Modified"] = format_datetime(stat.st_mtime)
    resp.headers["Content-Type"] = mime or "application/octet-stream"
    return resp

# DELETE — удаление файла или каталога (рекурсивно)
@app.route("/", methods=["DELETE"])
@app.route("/<path:file_path>", methods=["DELETE"])
def delete_resource(file_path=""):
    target = resolve_path(file_path)
    if target is None:
        return jsonify({"error": "Forbidden path"}), 403
    if not target.exists():
        return jsonify({"error": "Not found"}), 404
    if target == STORAGE_ROOT:
        return jsonify({"error": "Cannot delete storage root"}), 400

    if target.is_file():
        target.unlink()
    else:
        shutil.rmtree(target)
    return Response(status=204)


@app.errorhandler(405)
def method_not_allowed(e):
    return jsonify({"error": "Method Not Allowed"}), 405

@app.errorhandler(500)
def internal_error(e):
    return jsonify({"error": "Internal Server Error", "detail": str(e)}), 500


if __name__ == "__main__":
    print(f"Storage root: {STORAGE_ROOT}")
    print("Listening on http://0.0.0.0:5000")
    app.run(host="0.0.0.0", port=5000, debug=True)