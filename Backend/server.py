#TEST COMMAND python Backend\server.py


from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from email.parser import BytesParser
from email.policy import default
from urllib.parse import urlsplit, unquote, parse_qs, quote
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

PROJECT_ROOT = Path(__file__).resolve().parent.parent

STORAGE_DIR = PROJECT_ROOT / "storage"
UPLOAD_DIR = STORAGE_DIR / "uploads"

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

METADATA_FILE = STORAGE_DIR / "upload_metadata.json"

MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_REQUEST_SIZE = 51 * 1024 * 1024

ALLOWED_EXTENSIONS = {
    ".html", ".htm", ".txt",
    ".png", ".jpg", ".jpeg", ".webp"
}

FILE_EXPIRATION = 120
CLEANUP_INTERVAL = 1

stop_cleanup = Event()
metadata_lock = Lock()

upload_times = {}


# --------------------------------------------------
# UPLOAD METADATA
# --------------------------------------------------

def load_upload_metadata():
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
    with metadata_lock:
        timestamp = upload_times.get(filename)

    if timestamp is not None:
        return timestamp

    return file_path.stat().st_mtime


# --------------------------------------------------
# FILE EXPIRATION
# --------------------------------------------------

def cleanup_expired_files():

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

    while not stop_cleanup.wait(CLEANUP_INTERVAL):
        cleanup_expired_files()


# --------------------------------------------------
# REQUEST HANDLER
# --------------------------------------------------

class HTTPRequestHandler(BaseHTTPRequestHandler):

    protocol_version = "HTTP/1.1"

    # --------------------------------------------------
    # COMMON RESPONSE HELPERS
    # --------------------------------------------------

    def send_json(self, status, data):

        body = json.dumps(
            data,
            indent=4
        ).encode("utf-8")

        self.send_response(status)

        self.send_header(
            "Content-Type",
            "application/json; charset=utf-8"
        )

        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")

        self.end_headers()

        if self.command != "HEAD":
            self.wfile.write(body)


    def read_body(self):

        try:
            content_length = int(
                self.headers.get("Content-Length", "0")
            )

        except ValueError:
            self.send_json(400, {
                "error": "Invalid Content-Length."
            })
            return None

        if content_length < 0 or content_length > MAX_REQUEST_SIZE:

            self.send_json(413, {
                "error": "Request body is too large."
            })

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
    # ETAG / CACHE
    # --------------------------------------------------

    def not_modified(self, etag, modified_timestamp):

        client_etag = self.headers.get("If-None-Match")

        if client_etag:

            tags = [
                tag.strip()
                for tag in client_etag.split(",")
            ]

            if "*" in tags or etag in tags:
                return True

            return False

        client_modified = self.headers.get("If-Modified-Since")

        if client_modified:

            try:
                client_time = parsedate_to_datetime(
                    client_modified
                )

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

        self.send_header(
            "Cache-Control",
            "max-age=120, must-revalidate"
        )

        self.send_header("Content-Length", "0")

        self.end_headers()


    def send_json_with_cache(self, data, etag, modified_timestamp):

        if self.not_modified(etag, modified_timestamp):

            self.send_not_modified(
                etag,
                modified_timestamp
            )

            return

        body = json.dumps(
            data,
            indent=4
        ).encode("utf-8")

        self.send_response(200)

        self.send_header(
            "Content-Type",
            "application/json; charset=utf-8"
        )

        self.send_header("Content-Length", str(len(body)))
        self.send_header("ETag", etag)

        self.send_header(
            "Last-Modified",
            formatdate(modified_timestamp, usegmt=True)
        )

        self.send_header(
            "Cache-Control",
            "max-age=120, must-revalidate"
        )

        self.end_headers()

        if self.command != "HEAD":
            self.wfile.write(body)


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

        files.sort(
            key=lambda item: item["name"].lower()
        )

        etag_data = json.dumps(
            files,
            sort_keys=True
        ).encode("utf-8")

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

        message = (
            f"Content-Type: {content_type}\r\n"
            "MIME-Version: 1.0\r\n\r\n"
        ).encode("utf-8") + body

        try:
            multipart = BytesParser(
                policy=default
            ).parsebytes(message)

        except Exception:
            self.send_json(400, {
                "error": "Invalid multipart request."
            })
            return

        if not multipart.is_multipart():

            self.send_json(400, {
                "error": "Invalid multipart body."
            })

            return

        uploaded = []
        errors = []

        for part in multipart.iter_parts():

            if part.get_content_disposition() != "form-data":
                continue

            if part.get_param(
                "name",
                header="content-disposition"
            ) != "files":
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

                with open(save_path, "xb") as file:
                    file.write(data)

                upload_time = time.time()

                register_upload(
                    filename,
                    upload_time
                )

                uploaded.append({
                    "name": filename,
                    "size": len(data),
                    "expires_in": FILE_EXPIRATION,
                    "location": f"/uploads/{filename}"
                })

                print(
                    f"[UPLOAD] Saved: {filename} "
                    f"({len(data)} bytes)."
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

            status = (
                409
                if all(
                    "already exists" in item["error"]
                    for item in errors
                )
                else 400
            )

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

    def get_file(self, filename, default_range=None):

        cleanup_expired_files()

        filename = self.safe_filename(filename)

        if filename is None:

            self.send_json(400, {
                "error": "Invalid filename."
            })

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

            self.send_json(404, {
                "error": "File not found."
            })

            return

        etag = '"' + hashlib.sha256(file_data).hexdigest() + '"'

        modified_timestamp = stat.st_mtime

        if self.not_modified(etag, modified_timestamp):

            self.send_not_modified(
                etag,
                modified_timestamp
            )

            return

        content_type, _ = mimetypes.guess_type(filename)

        if content_type is None:
            content_type = "application/octet-stream"

        # --------------------------------------------------
        # RANGE REQUEST / 206 PARTIAL CONTENT
        # --------------------------------------------------

        # default_range is used by the Status Lab 206 example when the
        # client did not send its own Range header.
        range_header = self.headers.get("Range") or default_range

        if range_header and range_header.startswith("bytes="):

            try:

                range_value = range_header[6:]

                start_text, end_text = range_value.split("-", 1)

                if start_text == "":
                    suffix_length = int(end_text)

                    start = max(
                        0,
                        len(file_data) - suffix_length
                    )

                    end = len(file_data) - 1

                else:
                    start = int(start_text)

                    end = (
                        int(end_text)
                        if end_text
                        else len(file_data) - 1
                    )

                if (
                    start < 0
                    or start >= len(file_data)
                    or end < start
                ):
                    raise ValueError("Invalid range.")

                end = min(end, len(file_data) - 1)

                partial_data = file_data[start:end + 1]

                self.send_response(206)

                self.send_header("Content-Type", content_type)

                self.send_header(
                    "Content-Range",
                    f"bytes {start}-{end}/{len(file_data)}"
                )

                self.send_header(
                    "Accept-Ranges",
                    "bytes"
                )

                self.send_header(
                    "Content-Length",
                    str(len(partial_data))
                )

                self.send_header("ETag", etag)

                self.send_header(
                    "Last-Modified",
                    formatdate(modified_timestamp, usegmt=True)
                )

                self.send_header(
                    "Cache-Control",
                    "max-age=120, must-revalidate"
                )

                self.end_headers()

                if self.command != "HEAD":
                    self.wfile.write(partial_data)

                return

            except (ValueError, IndexError):

                self.send_response(416)

                self.send_header(
                    "Content-Range",
                    f"bytes */{len(file_data)}"
                )

                self.send_header("Content-Length", "0")

                self.end_headers()

                return

        # --------------------------------------------------
        # NORMAL 200 RESPONSE
        # --------------------------------------------------

        self.send_response(200)

        self.send_header("Content-Type", content_type)

        self.send_header(
            "Content-Length",
            str(len(file_data))
        )

        self.send_header("ETag", etag)

        self.send_header(
            "Last-Modified",
            formatdate(modified_timestamp, usegmt=True)
        )

        self.send_header(
            "Cache-Control",
            "max-age=120, must-revalidate"
        )

        self.send_header(
            "Content-Disposition",
            f'inline; filename="{filename}"'
        )

        self.end_headers()

        if self.command != "HEAD":
            self.wfile.write(file_data)


    # --------------------------------------------------
    # FILE PUT
    # --------------------------------------------------

    def put_file(self, filename):

        cleanup_expired_files()

        filename = self.safe_filename(filename)

        if filename is None:

            self.send_json(400, {
                "error": "Invalid filename or unsupported extension."
            })

            return

        body = self.read_body()

        if body is None:
            return

        if len(body) > MAX_FILE_SIZE:

            self.send_json(413, {
                "error": "File exceeds the 10 MB limit."
            })

            return

        file_path = UPLOAD_DIR / filename
        existed = file_path.exists()

        original_upload_time = None

        if existed:

            try:
                original_upload_time = get_upload_timestamp(
                    filename,
                    file_path
                )

            except FileNotFoundError:
                existed = False

        temporary_path = UPLOAD_DIR / f".{filename}.put-tmp"

        try:

            temporary_path.write_bytes(body)

            os.replace(
                temporary_path,
                file_path
            )

            if existed and original_upload_time is not None:

                register_upload(
                    filename,
                    original_upload_time
                )

            else:

                register_upload(
                    filename,
                    time.time()
                )

            status = 200 if existed else 201

            self.send_json(status, {
                "message": (
                    "File replaced successfully."
                    if existed
                    else "File created successfully."
                ),
                "name": filename,
                "size": len(body)
            })

        except OSError as error:

            temporary_path.unlink(missing_ok=True)

            self.send_json(500, {
                "error": f"Could not save file: {error}"
            })


    # --------------------------------------------------
    # FILE DELETE
    # --------------------------------------------------

    def delete_file(self, filename):

        cleanup_expired_files()

        filename = self.safe_filename(filename)

        if filename is None:

            self.send_json(400, {
                "error": "Invalid filename or unsupported extension."
            })

            return

        file_path = UPLOAD_DIR / filename

        if not file_path.exists() or not file_path.is_file():

            self.send_json(404, {
                "error": "File not found. It may have expired."
            })

            return

        try:

            file_path.unlink()

            remove_upload_timestamp(filename)

            self.send_response(204)

            self.send_header("Content-Length", "0")

            self.end_headers()

        except OSError as error:

            self.send_json(500, {
                "error": f"Could not delete file: {error}"
            })


    # --------------------------------------------------
    # STATUS LAB: FILE LOOKUP
    # --------------------------------------------------

    def get_status_lab_file(self):

        parsed = urlsplit(self.path)
        query = parse_qs(parsed.query)

        filename_values = query.get("file", [])

        if not filename_values:
            return None

        filename = self.safe_filename(filename_values[0])

        if filename is None:
            return None

        cleanup_expired_files()

        file_path = UPLOAD_DIR / filename

        if not file_path.exists() or not file_path.is_file():
            return None

        return filename


    # --------------------------------------------------
    # STATUS LAB: RESPONSE GENERATOR
    # --------------------------------------------------

    def status_lab(self, code, forced_filename=None):

        try:
            code = int(code)

        except (TypeError, ValueError):

            self.send_json(400, {
                "error": "Invalid status code."
            })

            return

        messages = {

            200: "OK: the selected uploaded file.",
            202: "Accepted: test request accepted for processing.",
            203: "Non-Authoritative Information: test response.",
            204: "No Content: successful response without a body.",
            205: "Reset Content: test response without a body.",
            206: "Partial Content: partial uploaded file representation.",

            300: "Multiple Choices: multiple representations are available.",
            301: "Moved Permanently: redirect to the uploaded file.",
            302: "Found: temporary redirect to the uploaded file.",
            303: "See Other: retrieve the result from another URL.",
            304: "Not Modified: validated uploaded file.",
            307: "Temporary Redirect: request method is preserved.",
            308: "Permanent Redirect: request method is preserved.",

            400: "Bad Request: deliberate Status Lab response.",
            401: "Unauthorized: authentication is required.",
            403: "Forbidden: access is deliberately refused.",
            405: "Method Not Allowed: simulated method restriction.",
            406: "Not Acceptable: requested representation is unavailable.",
            407: "Proxy Authentication Required: simulated response.",
            408: "Request Timeout: simulated response.",
            409: "Conflict: deliberate Status Lab response.",
            410: "Gone: test resource is no longer available.",
            413: "Content Too Large: simulated response.",
            414: "URI Too Long: simulated response.",
            415: "Unsupported Media Type: simulated response.",
            429: "Too Many Requests: simulated rate-limit response.",

            500: "Internal Server Error: deliberate test response.",
            501: "Not Implemented: simulated response.",
            502: "Bad Gateway: simulated gateway response.",
            503: "Service Unavailable: simulated maintenance response.",
            504: "Gateway Timeout: simulated gateway timeout.",
            505: "HTTP Version Not Supported: simulated response.",
            507: "Insufficient Storage: simulated storage response.",
            508: "Loop Detected: simulated loop response.",
            511: "Network Authentication Required: simulated response."
        }

        if code not in messages:

            self.send_json(400, {
                "error": "This status is not available in the Status Lab.",
                "available_statuses": sorted(messages.keys())
            })

            return

        if forced_filename is not None:
            filename = self.existing_upload(forced_filename)
        else:
            filename = self.get_status_lab_file()

        # Always consume the request body first so that a keep-alive
        # connection is never left with unread bytes.
        request_body = self.read_body()

        if request_body is None:
            return

        parsed = urlsplit(self.path)

        # --------------------------------------------------
        # FILE-BASED 200
        # --------------------------------------------------

        if code == 200:

            if not filename:

                self.send_json(404, {
                    "error": "Select a valid uploaded file using ?file=filename. "
                             "The file may have expired."
                })

                return

            self.get_file(filename)
            return

        # --------------------------------------------------
        # FILE-BASED 206
        # --------------------------------------------------

        if code == 206:

            if not filename:

                self.send_json(404, {
                    "error": "A valid uploaded file is required for 206. "
                             "The file may have expired."
                })

                return

            # The browser-provided Range header is used when present;
            # otherwise a default range is supplied.
            self.get_file(filename, default_range="bytes=0-99")
            return

        # --------------------------------------------------
        # FILE-BASED REDIRECTS
        # --------------------------------------------------

        if code in {301, 302, 303, 307, 308}:

            if not filename:

                self.send_json(400, {
                    "error": "A valid uploaded file is required for this redirect."
                })

                return

            # Redirect to the plain file API (it ignores X-Demo-Status),
            # so the redirect cannot loop.
            destination = f"/api/files/{quote(filename)}"

            self.send_response(code)

            self.send_header("Location", destination)

            self.send_header("Cache-Control", "no-store")

            self.send_header("Content-Length", "0")

            self.end_headers()

            return

        # --------------------------------------------------
        # 304 CONDITIONAL REQUEST
        # --------------------------------------------------

        if code == 304:

            # 304 is generated by the actual file endpoint using
            # If-None-Match or If-Modified-Since.
            #
            # A wildcard If-None-Match matches any existing file.
            if not filename:

                self.send_json(400, {
                    "error": "A valid uploaded file is required for 304."
                })

                return

            self.get_file(filename)
            return

        # --------------------------------------------------
        # 300 MULTIPLE CHOICES
        # --------------------------------------------------

        if code == 300:

            body = json.dumps({
                "status": 300,
                "message": messages[code],
                "choices": [
                    {
                        "type": "JSON",
                        "url": "/api/status-lab/200"
                    },
                    {
                        "type": "Uploaded file",
                        "url": (
                            f"/api/files/{filename}"
                            if filename
                            else None
                        )
                    }
                ],
                "selected_file": filename,
                "test_fixture": True
            }, indent=4).encode("utf-8")

            self.send_response(300)

            self.send_header(
                "Content-Type",
                "application/json; charset=utf-8"
            )

            self.send_header(
                "Content-Length",
                str(len(body))
            )

            self.send_header("Cache-Control", "no-store")

            self.end_headers()

            if self.command != "HEAD":
                self.wfile.write(body)

            return

        # --------------------------------------------------
        # 204 AND 205
        # --------------------------------------------------

        if code in {204, 205}:

            self.send_response(code)

            self.send_header("Content-Length", "0")

            self.send_header("Cache-Control", "no-store")

            self.end_headers()

            return

        # --------------------------------------------------
        # OTHER STATUS RESPONSES
        # --------------------------------------------------

        try:
            request_body_text = request_body.decode("utf-8")

        except UnicodeDecodeError:
            request_body_text = (
                f"[Binary request body: {len(request_body)} bytes]"
            )

        body = json.dumps({

            "status": code,

            "status_text": self.responses.get(
                code,
                ("Test Response", "")
            )[0],

            "message": messages[code],

            "test_fixture": True,

            "selected_file": filename,

            "file_exists": filename is not None,

            "request": {
                "method": self.command,
                "path": parsed.path,
                "headers": dict(self.headers.items()),
                "body": request_body_text,
                "body_size": len(request_body)
            },

            "note": (
                "Generated by RocketBrowser Status Lab. "
                "This is a controlled educational response, "
                "not a production API error."
            )

        }, indent=4).encode("utf-8")

        self.send_response(code)

        self.send_header(
            "Content-Type",
            "application/json; charset=utf-8"
        )

        self.send_header(
            "Content-Length",
            str(len(body))
        )

        self.send_header("Cache-Control", "no-store")

        if code == 401:
            self.send_header(
                "WWW-Authenticate",
                'Basic realm="RocketBrowser Status Lab"'
            )

        elif code == 405:
            self.send_header(
                "Allow",
                "GET, HEAD, OPTIONS"
            )

        elif code == 407:
            self.send_header(
                "Proxy-Authenticate",
                'Basic realm="RocketBrowser Test Proxy"'
            )

        elif code in {429, 503}:
            self.send_header("Retry-After", "30")

        elif code == 415:
            self.send_header(
                "Accept",
                "application/json"
            )

        self.end_headers()

        if self.command != "HEAD":
            self.wfile.write(body)


    # --------------------------------------------------
    # STATUS LAB ROUTER
    # --------------------------------------------------

    def existing_upload(self, raw_name):

        filename = self.safe_filename(raw_name)

        if filename is None:
            return None

        cleanup_expired_files()

        if not (UPLOAD_DIR / filename).is_file():
            return None

        return filename


    # --------------------------------------------------
    # UPLOAD URL ROUTER  (/uploads/<file>)
    # --------------------------------------------------
    #
    # The status comes from the request itself:
    #   - X-Demo-Status header  -> fixture response for that status
    #   - GET / HEAD            -> 200, or 206 (Range), 304 (If-None-Match)
    #   - PUT / DELETE          -> real replace / delete
    #   - POST / PATCH          -> 405 Method Not Allowed

    def route_uploads(self):

        path = urlsplit(self.path).path
        filename = path[len("/uploads/"):]

        demo_status = self.headers.get("X-Demo-Status")

        if demo_status:
            self.status_lab(demo_status, forced_filename=filename)
            return True

        method = self.command

        if method in {"GET", "HEAD"}:
            self.get_file(filename)

        elif method == "PUT":
            self.put_file(filename)

        elif method == "DELETE":
            self.delete_file(filename)

        elif method == "OPTIONS":
            self.send_response(204)
            self.send_header("Allow", "GET, HEAD, PUT, DELETE, OPTIONS")
            self.send_header("Content-Length", "0")
            self.end_headers()

        else:
            if self.read_body() is None:
                return True

            body = json.dumps({
                "error": f"{method} is not allowed on an uploaded file.",
                "allowed_methods": ["GET", "HEAD", "PUT", "DELETE"]
            }, indent=4).encode("utf-8")

            self.send_response(405)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Allow", "GET, HEAD, PUT, DELETE, OPTIONS")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        return True


    def route_status_lab(self):

        path = urlsplit(self.path).path

        if path.startswith("/uploads/"):
            return self.route_uploads()

        if not path.startswith("/api/status-lab/"):
            return False

        code = path.rsplit("/", 1)[-1]

        self.status_lab(code)

        return True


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

        if self.route_status_lab():
            return

        if path == "/api/files":
            self.list_files()

        elif path.startswith("/api/files/"):

            filename = path[len("/api/files/"):]

            self.get_file(filename)

        else:
            self.process_request()


    def do_POST(self):

        path = urlsplit(self.path).path

        if self.route_status_lab():
            return

        if path == "/api/upload":
            self.upload_files()

        else:
            self.process_request()


    def do_PUT(self):

        path = urlsplit(self.path).path

        if self.route_status_lab():
            return

        if path.startswith("/api/files/"):

            filename = path[len("/api/files/"):]

            self.put_file(filename)

        else:
            self.process_request()


    def do_PATCH(self):

        if self.route_status_lab():
            return

        self.process_request()


    def do_DELETE(self):

        path = urlsplit(self.path).path

        if self.route_status_lab():
            return

        if path.startswith("/api/files/"):

            filename = path[len("/api/files/"):]

            self.delete_file(filename)

        else:
            self.process_request()


    def do_HEAD(self):

        path = urlsplit(self.path).path

        if self.route_status_lab():
            return

        if path == "/api/files":
            self.list_files()

        elif path.startswith("/api/files/"):

            filename = path[len("/api/files/"):]

            self.get_file(filename)

        else:
            self.process_request()


    def do_OPTIONS(self):

        if self.route_status_lab():
            return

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
    print("Status Lab: enabled")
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