// --------------------------------------------------
// ROCKETBROWSER - FRONTEND SCRIPT
// --------------------------------------------------


console.log("ROCKETBROWSER script v4 loaded");


// --------------------------------------------------
// ELEMENTS
// --------------------------------------------------

const methodSelect = document.getElementById("method");
const urlInput = document.getElementById("url");
const sendBtn = document.getElementById("sendBtn");

const requestHeaders = document.getElementById("requestHeaders");
const requestBody = document.getElementById("requestBody");

const tabButtons = document.querySelectorAll(".tab[data-tab]");
const tabContents = document.querySelectorAll(".tab-content");

const fileInput = document.getElementById("fileInput");
const uploadBtn = document.getElementById("uploadBtn");
const uploadMessage = document.getElementById("uploadMessage");

const refreshBtn = document.getElementById("refreshBtn");
const cacheInfo = document.getElementById("cacheInfo");
const fileList = document.getElementById("fileList");

const responseStatus = document.getElementById("responseStatus");
const responseTime = document.getElementById("responseTime");
const responseSize = document.getElementById("responseSize");
const statusDescription = document.getElementById("statusDescription");
const responseHeaders = document.getElementById("responseHeaders");
const responseBody = document.getElementById("responseBody");

const statusCodeSelect = document.getElementById("statusCode");
const statusLabInfo = document.getElementById("statusLabInfo");
const testStatusBtn = document.getElementById("testStatusBtn");


// Always retrieve the real selector from the HTML.
function getStatusFileSelect() {
    return document.querySelector("#statusFile");
}

function getStatusFileInfo() {
    return document.querySelector("#statusFileInfo");
}


// --------------------------------------------------
// CONFIGURATION
// --------------------------------------------------

const API_BASE = "http://localhost:8085/api/";

// Uploaded files are requested directly at /uploads/<file>.
const UPLOADS_BASE = "http://localhost:8085/uploads/";

// Files expire after 120 seconds on the server, so the list must be
// refreshed much more often than that. 304 responses are cheap.
const REFRESH_INTERVAL = 5000;

let listETag = null;

const resourceETags = new Map();

let availableFiles = [];
let cachedFiles = [];

// File to auto-select right after an upload.
let preferredFile = null;

// Last file the Request Builder was prepared for.
let lastSyncedFile = "";


// --------------------------------------------------
// STATUS DESCRIPTIONS
// --------------------------------------------------

const statusDescriptions = {
    200: "OK - Request completed successfully.",
    201: "Created - Resource created successfully.",
    202: "Accepted - Request accepted for processing.",
    203: "Non-Authoritative Information - Response from an intermediary.",
    204: "No Content - Request completed without a response body.",
    205: "Reset Content - Request completed; reset the document view.",
    206: "Partial Content - Server returned part of the requested resource.",
    300: "Multiple Choices - Multiple representations are available.",
    301: "Moved Permanently - Resource has a permanent new location.",
    302: "Found - Resource is temporarily available elsewhere.",
    303: "See Other - Retrieve the result from another URL.",
    304: "Not Modified - The resource has not changed.",
    307: "Temporary Redirect - Repeat the request at another URL.",
    308: "Permanent Redirect - Resource has a permanent new URL.",
    400: "Bad Request - The request is invalid.",
    401: "Unauthorized - Authentication is required.",
    403: "Forbidden - The server refuses the request.",
    404: "Not Found - Requested resource does not exist.",
    405: "Method Not Allowed - This method is not supported.",
    406: "Not Acceptable - No acceptable representation is available.",
    407: "Proxy Authentication Required - Proxy authentication is required.",
    408: "Request Timeout - The server did not receive the request in time.",
    409: "Conflict - A resource conflict occurred.",
    410: "Gone - Resource is no longer available.",
    413: "Content Too Large - Request exceeds the allowed size.",
    414: "URI Too Long - Request URL is too long.",
    415: "Unsupported Media Type - Request format is not supported.",
    416: "Range Not Satisfiable - The requested range is invalid.",
    429: "Too Many Requests - Client sent too many requests.",
    500: "Internal Server Error - Unexpected server error.",
    501: "Not Implemented - Server does not support this functionality.",
    502: "Bad Gateway - Gateway received an invalid upstream response.",
    503: "Service Unavailable - Service is temporarily unavailable.",
    504: "Gateway Timeout - Gateway did not receive an upstream response in time.",
    505: "HTTP Version Not Supported - HTTP version is not supported.",
    507: "Insufficient Storage - Server cannot store the representation.",
    508: "Loop Detected - Server detected a processing loop.",
    511: "Network Authentication Required - Network access requires authentication."
};


// --------------------------------------------------
// STATUS LAB SCENARIO DEFINITIONS
// --------------------------------------------------

function getStatusScenario(code, filename) {

    // The request targets the uploaded file itself. The server decides the
    // status from the method, headers and body prepared below.
    // Without a selected file, the generic fixture URL is used instead.
    const url = filename
        ? `${UPLOADS_BASE}${encodeURIComponent(filename)}`
        : `${API_BASE}status-lab/${code}`;

    const name = filename || null;

    // A fixture request: the X-Demo-Status header tells the server which
    // status to answer with. The uploaded file is never changed or deleted.
    const fixture = (method, extraHeaders = {}, body = null, contentType = null) => {

        const hasBody = body !== null;

        return {
            method,
            headers: {
                "Accept": "application/json",
                ...(hasBody
                    ? { "Content-Type": contentType || "application/json" }
                    : {}),
                "X-Demo-Status": String(code),
                ...extraHeaders
            },
            body: !hasBody
                ? ""
                : typeof body === "string"
                    ? body
                    : JSON.stringify(body, null, 4),
            explanation:
                `${statusDescriptions[code]} ` +
                `The X-Demo-Status: ${code} header selects this response. ` +
                "Your uploaded file is not modified."
        };
    };

    const scenarios = {

        // --- Real file behaviour: no fixture header needed ---

        200: {
            method: "GET",
            headers: { "Accept": "*/*" },
            body: "",
            explanation:
                "200: A plain GET on the uploaded file. " +
                "No special header is needed."
        },

        206: {
            method: "GET",
            headers: {
                "Accept": "*/*",
                "Range": "bytes=0-99"
            },
            body: "",
            explanation:
                "206: The Range header makes the server return only " +
                "bytes 0-99 of the uploaded file."
        },

        304: {
            method: "GET",
            headers: {
                "Accept": "*/*",
                "If-None-Match": "*"
            },
            body: "",
            explanation:
                "304: The If-None-Match header matches the file's ETag, " +
                "so the server answers without a body."
        },

        405: {
            method: "POST",
            headers: {
                "Accept": "application/json",
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                action: "unsupported-method",
                file: name
            }, null, 4),
            explanation:
                "405: An upload URL accepts GET, HEAD, PUT and DELETE only. " +
                "A POST is refused. Change the method to GET to get the file."
        },

        // --- Fixture responses: selected with X-Demo-Status ---

        202: fixture("POST", {}, { file: name, action: "process" }),

        203: fixture("GET", { "X-Demo-Intermediary": "RocketBrowser" }),

        204: fixture("DELETE"),

        205: fixture("POST", {}, { action: "reset", file: name }),

        300: fixture("GET"),

        301: fixture("GET", { "Accept": "*/*" }),

        302: fixture("GET", { "Accept": "*/*" }),

        303: fixture("POST", {}, { action: "submit", file: name }),

        307: fixture("GET", { "Accept": "*/*" }),

        308: fixture("GET", { "Accept": "*/*" }),

        400: fixture("POST", {}, "{ invalid JSON"),

        401: fixture("GET"),

        403: fixture("GET", { "X-Demo-Access": "denied" }),

        406: fixture("GET", { "Accept": "application/xml" }),

        407: fixture("GET"),

        408: fixture("GET", { "X-Demo-Timeout": "true" }),

        409: fixture("POST", {}, {
            action: "create",
            file: name || "example.txt",
            conflict: true
        }),

        410: fixture("GET"),

        413: fixture("POST", {}, {
            file: name,
            simulatedSize: "larger-than-allowed"
        }),

        414: fixture("GET", { "X-Demo-Long-URI": "true" }),

        415: fixture(
            "POST",
            {},
            `<file>\n` +
            `    <name>${name || "example.txt"}</name>\n` +
            `    <action>upload</action>\n` +
            `</file>`,
            "application/xml"
        ),

        429: fixture("GET", { "X-Demo-Rate-Limit": "exceeded" }),

        500: fixture("GET"),

        501: fixture("POST", {}, {
            action: "unsupported-feature",
            file: name
        }),

        502: fixture("GET"),

        503: fixture("GET", { "X-Demo-Maintenance": "true" }),

        504: fixture("GET", { "X-Demo-Gateway-Timeout": "true" }),

        505: fixture("GET", { "X-Demo-HTTP-Version": "HTTP/9.9" }),

        507: fixture("PUT", {}, {
            file: name,
            action: "simulate-storage-limit"
        }),

        508: fixture("GET", { "X-Demo-Loop": "true" }),

        511: fixture("GET")
    };

    const scenario = scenarios[code];

    return scenario ? { url, ...scenario } : null;
}


// --------------------------------------------------
// DISPLAY RESPONSE
// --------------------------------------------------

function displayResponse(response, bodyText, elapsedTime, size) {

    responseStatus.textContent =
        `${response.status} ${response.statusText}`;

    statusDescription.textContent =
        statusDescriptions[response.status] ||
        "HTTP response received.";

    responseTime.textContent =
        `${elapsedTime.toFixed(2)} ms`;

    responseSize.textContent =
        `${size} bytes`;

    const displayedHeaders = [];

    response.headers.forEach((value, key) => {
        displayedHeaders.push(`${key}: ${value}`);
    });

    responseHeaders.textContent =
        displayedHeaders.length
            ? displayedHeaders.join("\n")
            : "No accessible response headers.";

    if (response.status === 304) {

        responseBody.textContent =
            "304 Not Modified.\n\n" +
            "The server confirms that the selected representation " +
            "has not changed. The client can reuse its cached representation.";

        return;
    }

    if (!bodyText) {
        responseBody.textContent = "No response body.";
        return;
    }

    try {
        responseBody.textContent =
            JSON.stringify(JSON.parse(bodyText), null, 4);
    } catch {
        responseBody.textContent = bodyText;
    }
}


// --------------------------------------------------
// DISPLAY ERROR
// --------------------------------------------------

function displayError(message) {

    responseStatus.textContent = "Request Error";

    statusDescription.textContent =
        "The request could not be completed.";

    responseHeaders.textContent = "No response headers.";
    responseBody.textContent = message;

    responseTime.textContent = "-";
    responseSize.textContent = "-";
}


// --------------------------------------------------
// PARSE REQUEST HEADERS
// --------------------------------------------------

function getRequestHeaders() {

    const headers = new Headers();

    if (!requestHeaders.value.trim()) {
        return headers;
    }

    const lines = requestHeaders.value.split("\n");

    for (const line of lines) {

        if (!line.trim()) {
            continue;
        }

        const separator = line.indexOf(":");

        if (separator === -1) {
            throw new Error(`Invalid header format: ${line}`);
        }

        const name = line.substring(0, separator).trim();
        const value = line.substring(separator + 1).trim();

        if (!name) {
            throw new Error("Header name cannot be empty.");
        }

        headers.append(name, value);
    }

    return headers;
}


// --------------------------------------------------
// MANUAL REQUEST SENDER
// --------------------------------------------------

async function sendRequest() {

    const method = methodSelect.value;
    const url = urlInput.value.trim();

    if (!url) {
        displayError("Please enter a URL.");
        return;
    }

    let headers;

    try {
        headers = getRequestHeaders();
    } catch (error) {
        displayError(error.message);
        return;
    }

    // Automatic ETag support for repeated GET requests.
    // Skipped for Status Lab fixtures: an automatic If-None-Match would
    // turn a 200 or 206 demonstration into a 304 on the second click.
    const isStatusLab =
        url.includes("/status-lab/") || url.includes("/uploads/");
    const savedETag = resourceETags.get(url);

    if (
        method === "GET" &&
        savedETag &&
        !isStatusLab &&
        !headers.has("If-None-Match")
    ) {
        headers.set("If-None-Match", savedETag);
    }

    const options = {
        method,
        headers,
        cache: "no-store",
        redirect: "follow"
    };

    if (
        !["GET", "HEAD"].includes(method) &&
        requestBody.value.trim() !== ""
    ) {
        options.body = requestBody.value;
    }

    const startTime = performance.now();

    sendBtn.disabled = true;
    sendBtn.textContent = "Sending...";

    try {

        const response = await fetch(url, options);

        const bodyText = await response.text();

        const elapsedTime = performance.now() - startTime;
        const size = new Blob([bodyText]).size;

        const newETag = response.headers.get("ETag");

        if (newETag && !isStatusLab) {
            resourceETags.set(url, newETag);
        }

        if (response.status === 404) {
            resourceETags.delete(url);
        }

        displayResponse(
            response,
            bodyText,
            elapsedTime,
            size
        );

    } catch (error) {

        displayError(
            `Network error: ${error.message}\n\n` +
            "Check that Nginx and the Python backend are running."
        );

    } finally {

        sendBtn.disabled = false;
        sendBtn.textContent = "Send Request";
    }
}


// --------------------------------------------------
// PREPARE STATUS REQUEST
// --------------------------------------------------

function prepareStatusRequest() {

    const code = Number(statusCodeSelect.value);

    if (!code) {

        statusLabInfo.textContent =
            "Select an HTTP status first.";

        return;
    }

    const selector = getStatusFileSelect();

    if (!selector) {

        statusLabInfo.textContent =
            "Error: HTML element #statusFile was not found.";

        console.error("Missing #statusFile element.");

        return;
    }

    const filename = selector.value;

    // Remember which file this request was built for.
    lastSyncedFile = filename;

    const fileRequiredStatuses = [
        200, 206, 301, 302, 303, 304, 307, 308
    ];

    if (fileRequiredStatuses.includes(code) && !filename) {

        statusLabInfo.textContent =
            `Status ${code} needs an uploaded file. Select one first.`;

        return;
    }

    const scenario = getStatusScenario(code, filename);

    if (!scenario) {

        statusLabInfo.textContent =
            "No example request is configured for this status.";

        return;
    }

    // Prepare the request builder without sending anything.
    methodSelect.value = scenario.method;
    urlInput.value = scenario.url;

    requestHeaders.value = Object.entries(scenario.headers)
        .map(([name, value]) => `${name}: ${value}`)
        .join("\n");

    requestBody.value = scenario.body;

    updateBodyAvailability();

    activateTab("headers");

    statusLabInfo.textContent =
        `${scenario.explanation}\n\n` +
        "Example prepared. You can edit the method, URL, headers or body. " +
        "Click Test Status when ready.";

    responseStatus.textContent = "Ready";

    statusDescription.textContent =
        `Status ${code} example prepared. Request not sent yet.`;
}


// --------------------------------------------------
// TEST CURRENT STATUS REQUEST
// --------------------------------------------------

async function testStatusCode() {

    const code = Number(statusCodeSelect.value);

    if (!code) {
        displayError("Select a status code first.");
        return;
    }

    if (!urlInput.value.trim()) {
        displayError("The Request Builder URL is empty.");
        return;
    }

    // IMPORTANT:
    // Do not regenerate the scenario here.
    // Send the exact current Request Builder values.

    if (statusLabInfo) {

        statusLabInfo.textContent =
            `Sending your current request for the selected ${code} example...`;
    }

    await sendRequest();

    if ([301, 302, 303, 307, 308].includes(code)) {

        statusLabInfo.textContent =
            "Redirect test sent. Fetch follows redirects automatically. " +
            "Open DevTools > Network to inspect the original redirect response.";

    } else {

        statusLabInfo.textContent =
            "Test request sent. The current Request Builder values were used.";
    }
}


// --------------------------------------------------
// UPLOAD FILES
// --------------------------------------------------

async function uploadFiles() {

    if (!fileInput.files.length) {

        uploadMessage.textContent =
            "Please select at least one file.";

        return;
    }

    const formData = new FormData();

    for (const file of fileInput.files) {
        formData.append("files", file);
    }

    uploadBtn.disabled = true;
    uploadBtn.textContent = "Uploading...";

    uploadMessage.textContent = "Uploading files...";

    const startTime = performance.now();

    try {

        const response = await fetch(
            `${API_BASE}upload`,
            {
                method: "POST",
                body: formData,
                cache: "no-store"
            }
        );

        const bodyText = await response.text();

        displayResponse(
            response,
            bodyText,
            performance.now() - startTime,
            new Blob([bodyText]).size
        );

        if (response.ok) {

            uploadMessage.textContent =
                "Upload successful. Refreshing uploaded files.";

            listETag = null;
            resourceETags.clear();

            fileInput.value = "";

            // Auto-select the first uploaded file in the Status Lab.
            try {

                const result = JSON.parse(bodyText);

                if (result.uploaded && result.uploaded.length) {
                    preferredFile = result.uploaded[0].name;
                }

            } catch {
                // Ignore a response that is not JSON.
            }

            await refreshFiles();

        } else {

            uploadMessage.textContent =
                "Upload failed. Check the Response panel.";
        }

    } catch (error) {

        uploadMessage.textContent =
            `Upload error: ${error.message}`;

        displayError(`Upload error: ${error.message}`);

    } finally {

        uploadBtn.disabled = false;
        uploadBtn.textContent = "Upload Files";
    }
}


// --------------------------------------------------
// UPDATE STATUS FILE SELECTOR
// --------------------------------------------------

function updateStatusFileSelector(files) {

    const selector = getStatusFileSelect();
    const info = getStatusFileInfo();

    if (!selector) {

        console.error(
            "STATUS LAB ERROR: No HTML element with id='statusFile' exists."
        );

        if (statusLabInfo) {
            statusLabInfo.textContent =
                "Error: Status Lab file selector was not found in HTML.";
        }

        return;
    }

    if (document.querySelectorAll("#statusFile").length > 1) {

        console.warn(
            "More than one element has id='statusFile'. " +
            "There should be only one."
        );
    }

    const validFiles = (Array.isArray(files) ? files : [])
        .filter(file => file && file.name);

    const previousSelection = selector.value;

    // Rebuild the option list from the backend list.
    selector.replaceChildren(
        new Option("Select an uploaded file...", "")
    );

    for (const file of validFiles) {

        selector.appendChild(
            new Option(
                `${file.name} (${file.size ?? 0} bytes)`,
                file.name
            )
        );
    }

    const exists = name =>
        Boolean(name) && validFiles.some(file => file.name === name);

    // Selection priority:
    // 1. A file that was just uploaded
    // 2. The file the user already selected
    // 3. The newest available file
    // 4. Nothing
    if (exists(preferredFile)) {

        selector.value = preferredFile;

    } else if (exists(previousSelection)) {

        selector.value = previousSelection;

    } else if (validFiles.length > 0) {

        selector.value = validFiles.reduce(
            (newest, file) =>
                (file.modified ?? 0) > (newest.modified ?? 0)
                    ? file
                    : newest
        ).name;

    } else {

        selector.value = "";
    }

    preferredFile = null;

    const selectedFile = selector.value;

    if (info) {

        if (validFiles.length === 0) {

            info.textContent =
                "No uploaded files available. Upload a file first.";

        } else {

            info.textContent =
                `[script v4] ${validFiles.length} file(s) loaded. ` +
                `Selected: ${selectedFile}. ` +
                `Files expire after 120 seconds.`;
        }
    }

    // Rebuild the Request Builder ONLY when the selected file changed.
    // This keeps polling from overwriting what the user is editing.
    if (selectedFile !== lastSyncedFile) {

        lastSyncedFile = selectedFile;

        if (Number(statusCodeSelect.value)) {
            prepareStatusRequest();
        }
    }

    console.log("ROCKETBROWSER FILE SYNCHRONIZATION:", {
        backendFiles: validFiles,
        optionCount: selector.options.length,
        selectedFile
    });
}


// --------------------------------------------------
// DISPLAY SERVER FILES
// --------------------------------------------------

function displayFiles(files) {

    availableFiles = Array.isArray(files) ? files : [];

    fileList.replaceChildren();

    if (availableFiles.length === 0) {

        const message = document.createElement("p");

        message.textContent =
            "No files currently stored on the server.";

        fileList.appendChild(message);

        return;
    }

    for (const file of availableFiles) {

        const item = document.createElement("div");
        item.className = "file-item";

        const details = document.createElement("div");
        details.className = "file-details";

        const name = document.createElement("strong");
        name.textContent = file.name;

        const size = document.createElement("span");
        size.textContent = ` ${file.size} bytes`;

        details.appendChild(name);
        details.appendChild(size);

        const getButton = document.createElement("button");

        getButton.type = "button";
        getButton.textContent = "GET";

        getButton.addEventListener("click", () => {

            methodSelect.value = "GET";

            urlInput.value =
                `${UPLOADS_BASE}${encodeURIComponent(file.name)}`;

            requestHeaders.value = "Accept: */*";
            requestBody.value = "";

            updateBodyAvailability();

            sendRequest();
        });

        item.appendChild(details);
        item.appendChild(getButton);

        fileList.appendChild(item);
    }
}


// --------------------------------------------------
// REFRESH FILES WITH ETAG + STATUS LAB SYNCHRONIZATION
// --------------------------------------------------

async function refreshFiles() {

    const url = `${API_BASE}files`;

    const headers = new Headers();

    if (listETag) {
        headers.set("If-None-Match", listETag);
    }

    try {

        const response = await fetch(url, {
            method: "GET",
            headers,
            cache: "no-store"
        });

        // No change on the server.
        // Reuse the previously cached list.
        if (response.status === 304) {

            displayFiles(cachedFiles);

            updateStatusFileSelector(cachedFiles);

            cacheInfo.textContent =
                `304 Not Modified - ${cachedFiles.length} file(s) unchanged.`;

            return;
        }

        if (!response.ok) {
            throw new Error(`Server returned ${response.status}`);
        }

        const data = await response.json();

        if (!Array.isArray(data.files)) {

            throw new Error(
                "Invalid API response: expected data.files to be an array."
            );
        }

        listETag = response.headers.get("ETag");

        // Save the exact list returned by the backend.
        cachedFiles = data.files;

        // Update Server Files.
        displayFiles(cachedFiles);

        // Update HTTP Status Lab.
        updateStatusFileSelector(cachedFiles);

        cacheInfo.textContent =
            `200 OK - File list updated. ${cachedFiles.length} file(s) found.`;

    } catch (error) {

        console.error("File refresh/synchronization error:", error);

        cacheInfo.textContent =
            `Could not refresh files: ${error.message}`;
    }
}


// --------------------------------------------------
// REQUEST BODY AVAILABILITY
// --------------------------------------------------

function updateBodyAvailability() {

    const method = methodSelect.value;

    const bodyAllowed =
        !["GET", "HEAD"].includes(method);

    requestBody.disabled = !bodyAllowed;

    if (!bodyAllowed) {

        requestBody.placeholder =
            `${method} requests cannot contain a request body.`;

    } else {

        requestBody.placeholder =
            `Enter the ${method} request body...`;
    }
}


// --------------------------------------------------
// TABS
// --------------------------------------------------

function activateTab(tabName) {

    tabButtons.forEach(button => {

        button.classList.toggle(
            "active",
            button.dataset.tab === tabName
        );
    });

    tabContents.forEach(content => {

        content.classList.toggle(
            "active",
            content.id === tabName
        );
    });
}


// --------------------------------------------------
// EVENT LISTENERS
// --------------------------------------------------

sendBtn.addEventListener("click", sendRequest);

uploadBtn.addEventListener("click", uploadFiles);

refreshBtn.addEventListener("click", refreshFiles);

testStatusBtn.addEventListener("click", testStatusCode);


// Selecting a status prepares an example.
// It does not execute the request.
statusCodeSelect.addEventListener(
    "change",
    prepareStatusRequest
);


// Changing the selected file rebuilds the example (and the URL).
const statusFileSelect = getStatusFileSelect();

if (statusFileSelect) {

    statusFileSelect.addEventListener("change", () => {

        lastSyncedFile = statusFileSelect.value;

        if (Number(statusCodeSelect.value)) {
            prepareStatusRequest();
        }
    });
}


methodSelect.addEventListener(
    "change",
    updateBodyAvailability
);


tabButtons.forEach(button => {

    button.addEventListener("click", () => {

        activateTab(button.dataset.tab);
    });
});


// Refresh immediately when the user returns to this browser tab.
document.addEventListener("visibilitychange", () => {

    if (!document.hidden) {
        refreshFiles();
    }
});


// --------------------------------------------------
// INITIALIZATION
// --------------------------------------------------

updateBodyAvailability();

// Load files immediately.
refreshFiles();

// Keep the file list and Status Lab selector synchronized.
setInterval(refreshFiles, REFRESH_INTERVAL);


// --------------------------------------------------
// END OF ROCKETBROWSER SCRIPT
// --------------------------------------------------