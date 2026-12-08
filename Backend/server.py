
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from email.parser import BytesParser
from email.policy import default
from urllib.parse import urlsplit, unquote
from email.utils import formatdate, parsedate_to_datetime
from threading import Thread, Event, Lock
import hashlib
import json
import mimetypes
import os
import time


# --------------------------------------------------
# SERVER CONFIGURATION
# --------------------------------------------------

HOST = "127.0.0.1"
PORT = 5000

UPLOAD_DIR = Path(__file__).resolve().parent / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# Keep upload timestamps outside the uploads folder.
# This prevents file retrieval or editing from resetting expiration.
METADATA_FILE = Path(__file__).resolve().parent / "upload_metadata.json"

MAX_FILE_SIZE = 10 * 1024 * 1024       # 10 MB per file
MAX_REQUEST_SIZE = 51 * 1024 * 1024    # 51 MB per request

ALLOWED_EXTENSIONS = {
    ".html", ".htm", ".txt",
    ".png", ".jpg", ".jpeg", ".webp"
}

FILE_EXPIRATION = 120       # 2 minutes
CLEANUP_INTERVAL = 1        # Check every second

stop_cleanup = Event()
metadata_lock = Lock()

# { "filename.txt": upload_timestamp }
upload_times = {}


# --------------------------------------------------
# UPLOAD TIMESTAMP MANAGEMENT
# --------------------------------------------------

def load_upload_metadata():
    """Load saved upload timestamps when the server starts."""
    global upload_times

    if not METADATA_FILE.exists():
        upload_times = {}
        return

    try:
        with open(METADATA_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)

        if isinstance(data, dict):
            upload_times = {
                str(name): float(timestamp)
                for name, timestamp in data.items()
            }
        else:
            upload_times = {}

    except (OSError, ValueError, TypeError):
        print("[WARNING] Could not load upload metadata.")
        upload_times = {}


def save_upload_metadata():
    """Persist upload timestamps so restarts do not reset expiration."""
    temporary_file = METADATA_FILE.with_suffix(".tmp")

    with metadata_lock:
        try:
            with open(temporary_file, "w", encoding="utf-8") as file:
                json.dump(upload_times, file, indent=4)

            os.replace(temporary_file, METADATA_FILE)

        except OSError as error:
            print(f"[METADATA ERROR] {error}")


def register_upload(filename, timestamp):
    with metadata_lock:
        upload_times[filename] = timestamp

    save_upload_metadata()


def remove_upload_timestamp(filename):
    with metadata_lock:
        upload_times.pop(filename, None)

    save_upload_metadata()


def get_upload_timestamp(filename, file_path):
    """Return the original upload time, falling back to file mtime."""
    with metadata_lock:
        timestamp = upload_times.get(filename)

    if timestamp is not None:
        return timestamp

    # Fallback for files that existed before metadata was introduced.
    return file_path.stat().st_mtime


# --------------------------------------------------
# AUTOMATIC FILE EXPIRATION
# --------------------------------------------------

def cleanup_expired_files():
    """Physically delete files 120 seconds after their upload."""
    now = time.time()

    for path in UPLOAD_DIR.iterdir():
        if not path.is_file():
            continue

        if path.suffix.lower() not in ALLOWED_EXTENSIONS:
            continue

        try:
            upload_time = get_upload_timestamp(path.name, path)
            age = now - upload_time

            if age >= FILE_EXPIRATION:
                path.unlink()
                remove_upload_timestamp(path.name)

                print(
                    f"[EXPIRATION] Deleted: {path.name} "
                    f"(age: {int(age)} seconds)"
                )

        except FileNotFoundError:
            remove_upload_timestamp(path.name)

        except OSError as error:
            print(f"[EXPIRATION ERROR] {path.name}: {error}")


def cleanup_worker():
    """Run automatic cleanup in the background."""
    while not stop_cleanup.wait(CLEANUP_INTERVAL):
        cleanup_expired_files()


# --------------------------------------------------
# HTTP REQUEST HANDLER
# --------------------------------------------------

class HTTPRequestHandler(BaseHTTPRequestHandler):

    protocol_version = "HTTP/1.1"

    # --------------------------------------------------
    # COMMON RESPONSE FUNCTIONS
    # --------------------------------------------------

    def send_json(self, status, data):
        response_body = json.dumps(data, indent=4).encode("utf-8")

        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(response_body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

        if self.command != "HEAD":
            self.wfile.write(response_body)

    def read_body(self):
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_json(400, {"error": "Invalid Content-Length."})
            return None

        if content_length < 0 or content_length > MAX_REQUEST_SIZE:
            self.send_json(413, {"error": "Request body is too large."})
            return None

        return self.rfile.read(content_length)

    def safe_filename(self, filename):
        filename = unquote(filename or "").strip()

        if not filename or filename in {".", ".."}:
            return None

        if "/" in filename or "\\" in filename:
            return None

        if any(char in filename for char in '<>:"|?*'):
            return None

        if filename.endswith((".", " ")):
            return None

        if Path(filename).suffix.lower() not in ALLOWED_EXTENSIONS:
            return None

        return filename

    # --------------------------------------------------
    # ETAG / CACHE FUNCTIONS
    # --------------------------------------------------

    def not_modified(self, etag, modified_timestamp):
        """Check If-None-Match and If-Modified-Since."""
        client_etag = self.headers.get("If-None-Match")

        if client_etag:
            tags = [tag.strip() for tag in client_etag.split(",")]

            if "*" in tags or etag in tags:
                return True

            return False

        client_modified = self.headers.get("If-Modified-Since")

        if client_modified:
            try:
                client_time = parsedate_to_datetime(client_modified)
                server_time = int(modified_timestamp)
                client_time_value = int(client_time.timestamp())

                if client_time_value >= server_time:
                    return True

            except (TypeError, ValueError, OverflowError):
                pass

        return False

    def send_not_modified(self, etag, modified_timestamp):
        self.send_response(304)
        self.send_header("ETag", etag)
        self.send_header(
            "Last-Modified",
            formatdate(modified_timestamp, usegmt=True)
        )
        self.send_header("Cache-Control", "max-age=120, must-revalidate")
        self.end_headers()

    def send_json_with_cache(self, data, etag, modified_timestamp):
        if self.not_modified(etag, modified_timestamp):
            self.send_not_modified(etag, modified_timestamp)
            return

        response_body = json.dumps(data, indent=4).encode("utf-8")

        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(response_body)))
        self.send_header("ETag", etag)
        self.send_header(
            "Last-Modified",
            formatdate(modified_timestamp, usegmt=True)
        )
        self.send_header("Cache-Control", "max-age=120, must-revalidate")
        self.end_headers()

        if self.command != "HEAD":
            self.wfile.write(response_body)

    # --------------------------------------------------
    # FILE LIST
    # --------------------------------------------------

    def get_file_list(self):
        cleanup_expired_files()

        files = []
        modified_times = []

        for path in UPLOAD_DIR.iterdir():
            if not path.is_file():
                continue

            if path.suffix.lower() not in ALLOWED_EXTENSIONS:
                continue

            try:
                stat = path.stat()

                files.append({
                    "name": path.name,
                    "size": stat.st_size,
                    "modified": stat.st_mtime,
                    "modified_ns": stat.st_mtime_ns
                })

                modified_times.append(stat.st_mtime)

            except FileNotFoundError:
                continue

        files.sort(key=lambda item: item["name"].lower())

        # Include nanosecond modification times in the ETag calculation.
        etag_data = json.dumps(files, sort_keys=True).encode("utf-8")
        etag = '"' + hashlib.sha256(etag_data).hexdigest() + '"'

        modified_timestamp = max(
            modified_times,
            default=UPLOAD_DIR.stat().st_mtime
        )

        public_files = [
            {
                "name": item["name"],
                "size": item["size"],
                "modified": item["modified"]
            }
            for item in files
        ]

        return public_files, etag, modified_timestamp

    def list_files(self):
        files, etag, modified_timestamp = self.get_file_list()

        self.send_json_with_cache(
            {"files": files},
            etag,
            modified_timestamp
        )

    # --------------------------------------------------
    # FILE UPLOAD
    # --------------------------------------------------

    def upload_files(self):
        content_type = self.headers.get("Content-Type", "")

        if "multipart/form-data" not in content_type.lower():
            self.send_json(400, {
                "error": "Expected multipart/form-data."
            })
            return

        body = self.read_body()

        if body is None:
            return

        # Parse multipart data.
        message = (
            f"Content-Type: {content_type}\r\n"
            "MIME-Version: 1.0\r\n\r\n"
        ).encode("utf-8") + body

        try:
            multipart = BytesParser(policy=default).parsebytes(message)
        except Exception:
            self.send_json(400, {"error": "Invalid multipart request."})
            return

        if not multipart.is_multipart():
            self.send_json(400, {"error": "Invalid multipart body."})
            return

        uploaded = []
        errors = []

        for part in multipart.iter_parts():
            if part.get_content_disposition() != "form-data":
                continue

            if part.get_param("name", header="content-disposition") != "files":
                continue

            original_name = part.get_filename()

            if not original_name:
                continue

            filename = self.safe_filename(original_name)

            if filename is None:
                errors.append({
                    "name": original_name,
                    "error": "Invalid filename or unsupported extension."
                })
                continue

            data = part.get_payload(decode=True) or b""

            if len(data) > MAX_FILE_SIZE:
                errors.append({
                    "name": filename,
                    "error": "File exceeds the 10 MB limit."
                })
                continue

            save_path = UPLOAD_DIR / filename

            try:
                # Exclusive creation prevents accidental overwriting.
                with open(save_path, "xb") as file:
                    file.write(data)

                upload_time = time.time()
                register_upload(filename, upload_time)

                uploaded.append({
                    "name": filename,
                    "size": len(data),
                    "expires_in": FILE_EXPIRATION,
                    "location": f"/api/files/{filename}"
                })

                print(
                    f"[UPLOAD] Saved: {filename} "
                    f"({len(data)} bytes). Expires in 120 seconds."
                )

            except FileExistsError:
                errors.append({
                    "name": filename,
                    "error": "A file with this name already exists."
                })

            except OSError as error:
                errors.append({
                    "name": filename,
                    "error": str(error)
                })

        if not uploaded and errors:
            status = 409 if all(
                "already exists" in item["error"] for item in errors
            ) else 400

            self.send_json(status, {
                "message": "No files were uploaded.",
                "errors": errors
            })
            return

        self.send_json(201, {
            "message": "Upload completed successfully.",
            "uploaded": uploaded,
            "errors": errors
        })

    # --------------------------------------------------
    # FILE RETRIEVAL
    # --------------------------------------------------

    def get_file(self, filename):
        cleanup_expired_files()

        filename = self.safe_filename(filename)

        if filename is None:
            self.send_json(400, {"error": "Invalid filename."})
            return

        file_path = UPLOAD_DIR / filename

        if not file_path.exists() or not file_path.is_file():
            self.send_json(404, {
                "error": "File not found. It may have expired."
            })
            return

        try:
            file_data = file_path.read_bytes()
            stat = file_path.stat()
        except FileNotFoundError:
            self.send_json(404, {"error": "File not found."})
            return

        etag = '"' + hashlib.sha256(file_data).hexdigest() + '"'
        modified_timestamp = stat.st_mtime

        if self.not_modified(etag, modified_timestamp):
            self.send_not_modified(etag, modified_timestamp)
            return

        content_type, _ = mimetypes.guess_type(filename)

        if content_type is None:
            content_type = "application/octet-stream"

        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(file_data)))
        self.send_header("ETag", etag)
        self.send_header(
            "Last-Modified",
            formatdate(modified_timestamp, usegmt=True)
        )
        self.send_header("Cache-Control", "max-age=120, must-revalidate")
        self.send_header(
            "Content-Disposition",
            f'inline; filename="{filename}"'
        )
        self.end_headers()

        if self.command != "HEAD":
            self.wfile.write(file_data)

    # --------------------------------------------------
    # FILE UPDATE / DELETE
    # --------------------------------------------------

    def put_file(self, filename):
        """Create or completely replace a stored file using PUT."""
        cleanup_expired_files()

        filename = self.safe_filename(filename)
        if filename is None:
            self.send_json(400, {"error": "Invalid filename or unsupported extension."})
            return

        body = self.read_body()
        if body is None:
            return

        if len(body) > MAX_FILE_SIZE:
            self.send_json(413, {"error": "File exceeds the 10 MB limit."})
            return

        file_path = UPLOAD_DIR / filename
        existed = file_path.exists()

        # Preserve the original expiration deadline when replacing a file.
        original_upload_time = None
        if existed:
            try:
                original_upload_time = get_upload_timestamp(filename, file_path)
            except FileNotFoundError:
                existed = False

        temporary_path = Path(__file__).resolve().parent / f".{filename}.put-tmp"

        try:
            temporary_path.write_bytes(body)
            os.replace(temporary_path, file_path)

            if existed and original_upload_time is not None:
                register_upload(filename, original_upload_time)
            else:
                register_upload(filename, time.time())

            status = 200 if existed else 201
            self.send_json(status, {
                "message": "File replaced successfully." if existed else "File created successfully.",
                "name": filename,
                "size": len(body),
                "expires_in": max(
                    0,
                    int(FILE_EXPIRATION - (time.time() - get_upload_timestamp(filename, file_path)))
                )
            })

        except OSError as error:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass
            self.send_json(500, {"error": f"Could not save file: {error}"})

    def delete_file(self, filename):
        """Delete the file identified by the URL."""
        cleanup_expired_files()

        filename = self.safe_filename(filename)
        if filename is None:
            self.send_json(400, {"error": "Invalid filename or unsupported extension."})
            return

        file_path = UPLOAD_DIR / filename

        if not file_path.exists() or not file_path.is_file():
            self.send_json(404, {"error": "File not found. It may have expired."})
            return

        try:
            file_path.unlink()
            remove_upload_timestamp(filename)

            # 204 responses must not contain a response body.
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()

        except OSError as error:
            self.send_json(500, {"error": f"Could not delete file: {error}"})

    # --------------------------------------------------
    # HTTP STATUS LAB (CONTROLLED TEST FIXTURES)
    # --------------------------------------------------

    def status_lab(self, code):
        """Return a deliberate test response for the HTTP Status Lab."""
        try:
            code = int(code)
        except (TypeError, ValueError):
            self.send_json(400, {"error": "Invalid status code."})
            return

        messages = {
            202: "Accepted: test request accepted for processing.",
            203: "Non-Authoritative Information: test response.",
            205: "Reset Content: test response; no response body is sent.",
            206: "Partial Content: sample byte range returned.",
            300: "Multiple Choices: test response with multiple choices.",
            301: "Moved Permanently: test redirect.",
            302: "Found: test redirect.",
            303: "See Other: test redirect.",
            307: "Temporary Redirect: test redirect.",
            308: "Permanent Redirect: test redirect.",
            400: "Bad Request: deliberate Status Lab response.",
            401: "Unauthorized: authentication would be required.",
            403: "Forbidden: access is deliberately refused.",
            405: "Method Not Allowed: this test endpoint accepts GET only.",
            406: "Not Acceptable: no acceptable representation in this test.",
            407: "Proxy Authentication Required: simulated test response.",
            408: "Request Timeout: simulated test response.",
            409: "Conflict: deliberate Status Lab response.",
            410: "Gone: this test resource is no longer available.",
            413: "Content Too Large: simulated test response.",
            414: "URI Too Long: simulated test response.",
            415: "Unsupported Media Type: simulated test response.",
            429: "Too Many Requests: simulated rate-limit response.",
            500: "Internal Server Error: deliberate test response.",
            501: "Not Implemented: simulated test response.",
            502: "Bad Gateway: simulated gateway response.",
            503: "Service Unavailable: simulated maintenance response.",
            504: "Gateway Timeout: simulated gateway timeout.",
            505: "HTTP Version Not Supported: simulated test response."
        }

        if code not in messages:
            self.send_json(400, {
                "error": "This status is not available in the Status Lab.",
                "available_statuses": sorted(messages.keys())
            })
            return

        if code in {301, 302, 303, 307, 308}:
            self.send_response(code)
            self.send_header("Location", "/api/status-lab/redirect-target")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if code == 206:
            body = b"0123456789"
            self.send_response(206)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Range", "bytes 0-9/20")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return

        if code in {204, 205}:
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return

        body = json.dumps({
            "status": code,
            "status_text": self.responses.get(code, "Test Response"),
            "message": messages[code],
            "test_fixture": True,
            "note": "Generated by RocketBrowser Status Lab; not a production API result."
        }, indent=4).encode("utf-8")

        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")

        if code == 401:
            self.send_header("WWW-Authenticate", 'Basic realm="RocketBrowser Status Lab"')
        elif code == 405:
            self.send_header("Allow", "GET, HEAD, OPTIONS")
        elif code == 407:
            self.send_header("Proxy-Authenticate", 'Basic realm="RocketBrowser Test Proxy"')
        elif code in {429, 503}:
            self.send_header("Retry-After", "30")

        self.end_headers()
        self.wfile.write(body)

    def status_lab_redirect_target(self):
        self.send_json(200, {
            "message": "Redirect destination reached successfully.",
            "test_fixture": True
        })

    # --------------------------------------------------
    # GENERIC REQUEST HANDLER
    # --------------------------------------------------

    def process_request(self):
        body = self.read_body()

        if body is None:
            return

        parsed_url = urlsplit(self.path)

        try:
            body_text = body.decode("utf-8")
        except UnicodeDecodeError:
            body_text = f"[Binary data: {len(body)} bytes]"

        response_data = {
            "message": "Request received successfully",
            "http_version": self.request_version,
            "method": self.command,
            "path": parsed_url.path,
            "client_ip": self.client_address[0],
            "headers": dict(self.headers.items()),
            "body": body_text,
            "body_size": len(body)
        }

        self.send_json(200, response_data)

    # --------------------------------------------------
    # HTTP METHODS
    # --------------------------------------------------

    def do_GET(self):
        path = urlsplit(self.path).path

        if path == "/api/status-lab/redirect-target":
            self.status_lab_redirect_target()

        elif path.startswith("/api/status-lab/"):
            code = path.rsplit("/", 1)[-1]
            self.status_lab(code)

        elif path == "/api/files":
            self.list_files()

        elif path.startswith("/api/files/"):
            filename = path[len("/api/files/"):]
            self.get_file(filename)

        else:
            self.process_request()

    def do_POST(self):
        path = urlsplit(self.path).path

        print("POST REQUEST RECEIVED:", path)

        if path == "/api/upload":
            print("UPLOAD HANDLER CALLED")
            self.upload_files()
        else:
            self.process_request()

    def do_PUT(self):
        path = urlsplit(self.path).path

        if path.startswith("/api/files/"):
            filename = path[len("/api/files/"):]
            self.put_file(filename)
        else:
            self.process_request()

    def do_PATCH(self):
        # PATCH bodies are accepted and displayed by the generic test handler.
        # A real PATCH operation needs a defined patch-document format.
        self.process_request()

    def do_DELETE(self):
        path = urlsplit(self.path).path

        if path.startswith("/api/files/"):
            filename = path[len("/api/files/"):]
            self.delete_file(filename)
        else:
            self.process_request()

    def do_HEAD(self):
        path = urlsplit(self.path).path

        if path == "/api/files":
            self.list_files()

        elif path.startswith("/api/files/"):
            filename = path[len("/api/files/"):]
            self.get_file(filename)

        else:
            self.process_request()

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header(
            "Allow",
            "GET, POST, PUT, PATCH, DELETE, HEAD, OPTIONS"
        )
        self.send_header("Content-Length", "0")
        self.end_headers()

    # --------------------------------------------------
    # LOGGING
    # --------------------------------------------------

    def log_message(self, format_string, *args):
        print("[HTTP]", format_string % args)


# --------------------------------------------------
# START SERVER
# --------------------------------------------------

if __name__ == "__main__":

    load_upload_metadata()

    # Remove expired files before accepting requests.
    cleanup_expired_files()

    cleanup_thread = Thread(
        target=cleanup_worker,
        daemon=True
    )
    cleanup_thread.start()

    server = ThreadingHTTPServer(
        (HOST, PORT),
        HTTPRequestHandler
    )

    print("----------------------------------------")
    print("       RocketBrowser HTTP Server")
    print("----------------------------------------")
    print(f"Address: http://{HOST}:{PORT}")
    print(f"Upload folder: {UPLOAD_DIR}")
    print("Maximum file size: 10 MB")
    print("File expiration: 120 seconds")
    print("Cache validation: ETag / If-None-Match")
    print("----------------------------------------")

    try:
        server.serve_forever()

    except KeyboardInterrupt:
        print("\n[SERVER] Shutting down...")

    finally:
        stop_cleanup.set()
        server.shutdown()
        server.server_close()
        print("[SERVER] Stopped.")
