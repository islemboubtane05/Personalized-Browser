\#RocketBrowser



\*\*RocketBrowser\*\* is a small web application for experimenting with \*\*HTTP/1.1\*\*.

Build a request, send it, and inspect the status code, headers, timing and body of the response.

It also includes file upload, ETag-based caching and an \*\*HTTP Status Lab\*\* that triggers real status codes on your uploaded files.



> Educational mini-project: browser (HTML/CSS/JS) → \*\*Nginx\*\* (port 8085) → \*\*Python `http.server`\*\* backend (port 5000).



\---



\## Features



\- \*\*Request Builder\*\*: GET, POST, PUT, PATCH, DELETE, HEAD and OPTIONS with custom headers and body.

\- \*\*Response viewer\*\*: status code and description, response time, size, headers and body.

\- \*\*File upload\*\*: HTML, TXT, PNG, JPG, JPEG and WEBP files, up to 10 MB each.

\- \*\*Automatic expiry\*\*: uploaded files are deleted after \*\*120 seconds\*\*.

\- \*\*Caching\*\*: `ETag` / `If-None-Match` validation (`304 Not Modified`), plus `Range` requests (`206 Partial Content`).

\- \*\*HTTP Status Lab\*\*: pick an uploaded file and a status code; the method, URL, headers and body are filled in for you and stay editable.



\## Architecture



```

Browser ──► Nginx :8085 ──┬─► /            static frontend (HTML, CSS, JS)

&#x20;                         ├─► /api/        ──► Python backend :5000

&#x20;                         └─► /uploads/    ──► Python backend :5000

```



\## Project structure



```

HTTPBrowser/

├── Backend/

│   └── server.py            # Python HTTP server (all API logic)

├── Frontend/

│   ├── index.html

│   ├── script-v4.js         # frontend logic

│   └── style.css

├── nginx/

│   └── conf/sites/rocketbrowser.conf

├── storage/

│   ├── uploads/             # uploaded files (auto-deleted, not tracked by git)

│   └── upload\_metadata.json

├── README.md

└── TUTORIAL.md

```



\## Requirements



\- Python 3.9 or newer (standard library only, no `pip install` needed)

\- Nginx for Windows (`nginx.exe`)

\- Any modern browser



\## Quick start



\*\*1. Configure Nginx.\*\* Put this in `nginx/conf/sites/rocketbrowser.conf` and make sure `nginx.conf` contains `include sites/\*.conf;` inside its `http { }` block:



```nginx

server {

&#x20;   listen 8085;

&#x20;   server\_name localhost rocketbrowser;



&#x20;   root C:/HTTPBrowser/Frontend;

&#x20;   index index.html;



&#x20;   client\_max\_body\_size 51m;



&#x20;   location / {

&#x20;       try\_files $uri $uri/ =404;

&#x20;       add\_header Cache-Control "no-cache" always;

&#x20;   }



&#x20;   location /api/ {

&#x20;       proxy\_pass http://127.0.0.1:5000;

&#x20;       proxy\_http\_version 1.1;

&#x20;       proxy\_set\_header Host $host;

&#x20;       proxy\_set\_header X-Real-IP $remote\_addr;

&#x20;       proxy\_set\_header X-Forwarded-For $proxy\_add\_x\_forwarded\_for;

&#x20;       proxy\_set\_header X-Forwarded-Proto $scheme;

&#x20;   }



&#x20;   # Uploaded files go through Python so request headers can drive the status

&#x20;   location /uploads/ {

&#x20;       proxy\_pass http://127.0.0.1:5000;

&#x20;       proxy\_http\_version 1.1;

&#x20;       proxy\_set\_header Host $host;

&#x20;       proxy\_set\_header X-Real-IP $remote\_addr;

&#x20;       proxy\_set\_header X-Forwarded-For $proxy\_add\_x\_forwarded\_for;

&#x20;       proxy\_set\_header X-Forwarded-Proto $scheme;

&#x20;   }

}

```



Adjust the `root` path to your own project folder.



\*\*2. Start the backend\*\* (from the project root):



```powershell

python Backend\\server.py

```



\*\*3. Start Nginx\*\* (from the `nginx` folder):



```powershell

cd nginx

.\\nginx.exe -t

start .\\nginx.exe

```



\*\*4. Open\*\* <http://localhost:8085>



\## API reference



| Method | URL | Description |

|---|---|---|

| `GET` | `/api/files` | List uploaded files (with `ETag`, supports `304`) |

| `POST` | `/api/upload` | Upload files (`multipart/form-data`, field name `files`) |

| `GET` / `HEAD` | `/api/files/<name>` or `/uploads/<name>` | Download a file (`200`, `206` with `Range`, `304` with `If-None-Match`) |

| `PUT` | `/uploads/<name>` | Create or replace a file |

| `DELETE` | `/uploads/<name>` | Delete a file (`204`) |

| `POST` / `PATCH` | `/uploads/<name>` | `405 Method Not Allowed` |

| any | `/uploads/<name>` + header `X-Demo-Status: <code>` | Status Lab fixture response for that code |

| any | `/api/status-lab/<code>\[?file=<name>]` | Same fixtures, status selected in the path |



\## How the Status Lab works



Select an uploaded file and a status code. The Request Builder is filled in automatically, and the server picks the status from the request itself:



| Status | What triggers it |

|---|---|

| `200` | Plain `GET` on `/uploads/<file>` |

| `206` | `Range: bytes=0-99` header |

| `304` | `If-None-Match: \*` header |

| `405` | `POST` on the file URL |

| all others | `X-Demo-Status: <code>` header (the real file is never modified) |



Supported fixture codes: 202, 203, 204, 205, 300, 301, 302, 303, 307, 308, 400, 401, 403, 406, 407, 408, 409, 410, 413, 414, 415, 429, 500, 501, 502, 503, 504, 505, 507, 508 and 511.

Fixtures also send the matching headers (`Location`, `Allow`, `WWW-Authenticate`, `Retry-After`, ...).



\## Limits



\- 10 MB per file, 51 MB per request

\- Files expire 120 seconds after upload

\- Allowed extensions: `.html .htm .txt .png .jpg .jpeg .webp`



\## Troubleshooting



| Problem | Fix |

|---|---|

| `Network error` in the response panel | Check that both Nginx (8085) and `server.py` (5000) are running |

| Status Lab file list is empty | Upload a file first; remember files expire after 120 s |

| Page behaves like an old version | Hard refresh with `Ctrl+Shift+R`; check which `script` file `index.html` loads |

| Backend changes have no effect | Restart `server.py` (Python does not auto-reload) |

| Nginx config changes have no effect | Run `nginx.exe -t`, then stop and start Nginx |



Frontend files (`index.html`, JS, CSS) never need an Nginx restart.





