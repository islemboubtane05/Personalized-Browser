\# RocketBrowser 

\### HTTP/1.1 Testing Application



RocketBrowser is a web-based application designed to experiment with the HTTP/1.1 protocol. It provides an interface for sending HTTP requests, inspecting server responses, managing uploaded files, and testing HTTP status codes.



\## Features



\### 1. HTTP Request Builder

\- Supports GET, POST, PUT, PATCH, DELETE, HEAD and OPTIONS.

\- Allows users to enter custom URLs.

\- Supports custom request headers and request bodies.

\- Displays response status, description, headers, body, response time and response size.



\### 2. File Management

\- Uploads multiple files.

\- Supports HTML, TXT, PNG, JPG, JPEG and WEBP formats.

\- Maximum file size: 10 MB per file.

\- Stores uploaded files on the server.

\- Supports retrieving files using GET.

\- Supports replacing files using PUT.

\- Supports deleting files using DELETE.

\- Automatically removes uploaded files after 120 seconds.



\### 3. HTTP Caching

RocketBrowser implements conditional requests using:

\- `ETag`

\- `If-None-Match`

\- `304 Not Modified`



The file list is automatically refreshed every two minutes. Users can also refresh it manually.



\### 4. HTTP Status Lab

Provides controlled test responses for different HTTP status codes, covering:

\- 2xx – Successful responses

\- 3xx – Redirection responses

\- 4xx – Client errors

\- 5xx – Server errors



These responses are generated for educational testing and do not represent actual production API failures.



\## Technologies



| Component | Technology |

|---|---|

| Frontend | HTML, CSS, JavaScript |

| Backend | Python |

| HTTP Server | Python `ThreadingHTTPServer` |

| Web Server / Reverse Proxy | Nginx |

| Containerization | Docker and Docker Compose |



\## Project Structure



```text

HTTPBrowser/

│

├── Backend/

│   ├── Dockerfile

│   └── server.py

│

├── Frontend/

│   ├── Dockerfile

│   ├── index.html

│   ├── script.js

│   └── style.css

│

├── nginx/

│   └── conf/

│       ├── nginx.conf

│       └── sites/

│           └── rocketbrowser.conf

│

├── Tests/

│

├── docker-compose.yml

├── .gitignore

└── README.md

```



\## Architecture



RocketBrowser follows a client-server architecture.



1\. The browser displays the frontend interface.

2\. Nginx serves the frontend files and acts as a reverse proxy.

3\. Requests sent to `/api/` are forwarded to the Python backend.

4\. The Python server processes HTTP requests and returns responses.

5\. The frontend displays the results to the user.



\## Running the Project



\### Using Docker Compose



Make sure Docker Desktop is running.



From the project root, execute:



```bash

docker compose up --build

```



To stop the containers:



```bash

docker compose down

```



\### Local Development



The application can also be run using separate frontend, Nginx and Python server processes.



The Python backend listens on:



```text

http://127.0.0.1:5000

```



The RocketBrowser frontend is accessed through:



```text

http://localhost:8085/

```



Start the Python server from the Backend directory:



```bash

cd Backend

python server.py

```



Nginx must be configured to serve the frontend and forward `/api/` requests to the Python backend.



\## Testing



The application can be tested through its browser interface:



1\. Send different HTTP methods using the Request Builder.

2\. Upload and retrieve files.

3\. Test file replacement and deletion.

4\. Observe ETag-based cache validation.

5\. Generate controlled HTTP status responses using HTTP Status Lab.

6\. Inspect requests and responses using the browser Developer Tools, especially the Network tab.



\## Project Objective



The objective of RocketBrowser is to provide a practical environment for understanding HTTP/1.1 communication, request methods, response codes, headers, caching mechanisms and client-server architecture.



It combines theoretical networking concepts with practical implementation and experimentation.

