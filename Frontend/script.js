
// --------------------------------------------------
// ROCKETBROWSER - FRONTEND SCRIPT
// --------------------------------------------------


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
const testStatusBtn = document.getElementById("testStatusBtn");
const statusLabInfo = document.getElementById("statusLabInfo");


// --------------------------------------------------
// CONFIGURATION
// --------------------------------------------------

const API_BASE = "http://localhost:8085/api/";

const REFRESH_INTERVAL = 120000;

// ETag for the uploaded-files list.
let listETag = null;

// Separate ETags for manually requested resources.
const resourceETags = new Map();


// --------------------------------------------------
// HTTP STATUS DESCRIPTIONS
// --------------------------------------------------

const statusDescriptions = {
    200: "OK - Request completed successfully.",
    201: "Created - Resource created successfully.",
    204: "No Content - Request completed without a response body.",
    304: "Not Modified - The resource has not changed.",
    400: "Bad Request - The request is invalid.",
    404: "Not Found - The requested resource does not exist.",
    405: "Method Not Allowed - This method is not supported.",
    409: "Conflict - A resource with the same name already exists.",
    413: "Content Too Large - The request exceeds the allowed size.",
    202: "Accepted - The request has been accepted for processing.",
    203: "Non-Authoritative Information - The response is from a transforming intermediary.",
    205: "Reset Content - Request completed; reset the document view.",
    206: "Partial Content - The server returned the requested range.",
    300: "Multiple Choices - Multiple representations are available.",
    301: "Moved Permanently - The resource has a permanent new location.",
    302: "Found - The resource is temporarily available at another location.",
    303: "See Other - Retrieve the result from another URL.",
    307: "Temporary Redirect - Repeat the request at another URL.",
    308: "Permanent Redirect - The resource has a permanent new URL.",
    401: "Unauthorized - Authentication is required.",
    403: "Forbidden - The server refuses the request.",
    406: "Not Acceptable - No acceptable representation is available.",
    407: "Proxy Authentication Required - Proxy authentication is required.",
    408: "Request Timeout - The server did not receive the request in time.",
    410: "Gone - The resource is no longer available.",
    414: "URI Too Long - The request URL is too long.",
    415: "Unsupported Media Type - The request format is not supported.",
    429: "Too Many Requests - The client sent too many requests.",
    500: "Internal Server Error - An unexpected server error occurred.",
    501: "Not Implemented - The server does not support this functionality.",
    502: "Bad Gateway - The gateway received an invalid upstream response.",
    503: "Service Unavailable - The service is temporarily unavailable.",
    504: "Gateway Timeout - The gateway did not receive an upstream response in time.",
    505: "HTTP Version Not Supported - The HTTP version is not supported."
};


// --------------------------------------------------
// HELPER: DISPLAY RESPONSE
// --------------------------------------------------

function displayResponse(response, bodyText, elapsedTime, size) {

    if (responseStatus) {
        responseStatus.textContent =
            `${response.status} ${response.statusText}`;
    }

    if (statusDescription) {
        statusDescription.textContent =
            statusDescriptions[response.status] ||
            "HTTP response received.";
    }

    if (responseTime) {
        responseTime.textContent = `${elapsedTime.toFixed(2)} ms`;
    }

    if (responseSize) {
        responseSize.textContent = `${size} bytes`;
    }

    // Display only useful response headers.
    const usefulHeaders = [
        "content-type",
        "content-length",
        "etag",
        "last-modified",
        "cache-control",
        "allow",
        "location",
        "content-disposition",
        "www-authenticate",
        "proxy-authenticate",
        "retry-after",
        "content-range",
        "accept-ranges"
    ];

    const displayedHeaders = [];

    response.headers.forEach((value, key) => {
        if (usefulHeaders.includes(key.toLowerCase())) {
            displayedHeaders.push(`${key}: ${value}`);
        }
    });

    if (responseHeaders) {
        responseHeaders.textContent =
            displayedHeaders.length > 0
                ? displayedHeaders.join("\n")
                : "No relevant response headers.";
    }

    if (responseBody) {

        if (response.status === 304) {
            responseBody.textContent =
                "Not Modified.\n\n" +
                "The server confirms that this resource has not changed. " +
                "Your previously retrieved representation is still valid.";
        }

        else if (bodyText) {
            try {
                const json = JSON.parse(bodyText);
                responseBody.textContent = JSON.stringify(json, null, 4);
            } catch {
                responseBody.textContent = bodyText;
            }
        }

        else {
            responseBody.textContent = "No response body.";
        }
    }
}


// --------------------------------------------------
// HELPER: DISPLAY CLIENT-SIDE ERROR
// --------------------------------------------------

function displayError(message) {

    if (responseStatus) {
        responseStatus.textContent = "Request Error";
    }

    if (statusDescription) {
        statusDescription.textContent = "The request could not be completed.";
    }

    if (responseHeaders) {
        responseHeaders.textContent = "No response headers.";
    }

    if (responseBody) {
        responseBody.textContent = message;
    }

    if (responseTime) {
        responseTime.textContent = "-";
    }

    if (responseSize) {
        responseSize.textContent = "-";
    }
}


// --------------------------------------------------
// REQUEST HEADERS
// --------------------------------------------------

function getRequestHeaders() {

    const headers = new Headers();

    if (!requestHeaders || !requestHeaders.value.trim()) {
        return headers;
    }

    const lines = requestHeaders.value.split("\n");

    for (const line of lines) {

        if (!line.trim()) {
            continue;
        }

        const separator = line.indexOf(":");

        if (separator === -1) {
            throw new Error(
                `Invalid header format: ${line}`
            );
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
// MANUAL HTTP REQUEST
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

    // Automatically send the previous ETag for repeated GET requests.
    const savedETag = resourceETags.get(url);

    if (
        method === "GET" &&
        savedETag &&
        !headers.has("If-None-Match")
    ) {
        headers.set("If-None-Match", savedETag);
    }

    const options = {
        method: method,
        headers: headers,
        cache: "no-store"
    };

    // GET and HEAD requests do not send a request body.
    // DELETE/PATCH bodies are sent if entered.
    if (
        method !== "GET" &&
        method !== "HEAD" &&
        requestBody &&
        requestBody.value.trim() !== ""
    ) {
        options.body = requestBody.value;
    }

    const startTime = performance.now();

    if (sendBtn) {
        sendBtn.disabled = true;
        sendBtn.textContent = "Sending...";
    }

    try {

        const response = await fetch(url, options);

        const endTime = performance.now();
        const elapsedTime = endTime - startTime;

        const bodyText = await response.text();

        const size = new Blob([bodyText]).size;

        // Save the new ETag for the next GET request.
        const newETag = response.headers.get("ETag");

        if (newETag) {
            resourceETags.set(url, newETag);
        }

        // If the resource no longer exists, discard its old ETag.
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
            "Check that Nginx and the Python server are running."
        );

    } finally {

        if (sendBtn) {
            sendBtn.disabled = false;
            sendBtn.textContent = "Send Request";
        }
    }
}


// --------------------------------------------------
// HTTP STATUS LAB
// --------------------------------------------------

async function testStatusCode() {

    const code = Number(statusCodeSelect.value);
    const testURL = `${API_BASE}status-lab/${code}`;

    if (statusLabInfo) {
        statusLabInfo.textContent =
            `Sending a controlled ${code} test response...`;
    }

    // Fetch automatically follows redirects. The final response is shown
    // here; inspect DevTools > Network for the original 3xx response.
    if (urlInput) {
        urlInput.value = testURL;
    }

    if (methodSelect) {
        methodSelect.value = "GET";
        updateBodyAvailability();
    }

    if (requestHeaders) {
        requestHeaders.value = "";
    }

    if (requestBody) {
        requestBody.value = "";
    }

    await sendRequest();

    if (statusLabInfo) {

        if ([301, 302, 303, 307, 308].includes(code)) {
            statusLabInfo.textContent =
                `${code} redirect test sent. Fetch follows redirects automatically, ` +
                `so the Response panel may show the destination response. ` +
                `Open DevTools > Network and select the status-lab request ` +
                `to see the original ${code}.`;
        } else {
            statusLabInfo.textContent =
                `Status ${code} test completed. Check the Response panel and response headers.`;
        }
    }
}


// --------------------------------------------------
// UPLOAD FILES
// --------------------------------------------------

async function uploadFiles() {

    if (!fileInput || !fileInput.files.length) {

        if (uploadMessage) {
            uploadMessage.textContent = "Please select at least one file.";
        }

        return;
    }

    const formData = new FormData();

    for (const file of fileInput.files) {
        formData.append("files", file);
    }

    if (uploadBtn) {
        uploadBtn.disabled = true;
        uploadBtn.textContent = "Uploading...";
    }

    if (uploadMessage) {
        uploadMessage.textContent = "Uploading files...";
    }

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

        const endTime = performance.now();
        const elapsedTime = endTime - startTime;

        const bodyText = await response.text();

        const size = new Blob([bodyText]).size;

        displayResponse(
            response,
            bodyText,
            elapsedTime,
            size
        );

        if (response.ok) {

            if (uploadMessage) {
                uploadMessage.textContent =
                    "Upload successful. Files expire after 120 seconds.";
            }

            // Clear old ETags because the server's resources have changed.
            listETag = null;
            resourceETags.clear();

            fileInput.value = "";

            // Refresh the server file list.
            await refreshFiles();

        } else {

            if (uploadMessage) {
                uploadMessage.textContent =
                    "Upload failed. Check the Response panel.";
            }
        }

    } catch (error) {

        if (uploadMessage) {
            uploadMessage.textContent =
                `Upload error: ${error.message}`;
        }

        displayError(`Upload error: ${error.message}`);

    } finally {

        if (uploadBtn) {
            uploadBtn.disabled = false;
            uploadBtn.textContent = "Upload Files";
        }
    }
}


// --------------------------------------------------
// DISPLAY SERVER FILES
// --------------------------------------------------

function displayFiles(files) {

    if (!fileList) {
        return;
    }

    fileList.replaceChildren();

    if (!files || files.length === 0) {

        const emptyMessage = document.createElement("p");
        emptyMessage.textContent = "No files currently stored on the server.";

        fileList.appendChild(emptyMessage);
        return;
    }

    for (const file of files) {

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
        getButton.textContent = "GET";
        getButton.type = "button";

        getButton.addEventListener("click", () => {

            const fileURL =
                `${API_BASE}files/${encodeURIComponent(file.name)}`;

            if (methodSelect) {
                methodSelect.value = "GET";
            }

            if (urlInput) {
                urlInput.value = fileURL;
            }

            sendRequest();
        });

        item.appendChild(details);
        item.appendChild(getButton);

        fileList.appendChild(item);
    }
}


// --------------------------------------------------
// AUTOMATIC FILE LIST REFRESH + ETAG
// --------------------------------------------------

async function refreshFiles() {

    const url = `${API_BASE}files`;

    const headers = new Headers();

    if (listETag) {
        headers.set("If-None-Match", listETag);
    }

    try {

        const response = await fetch(
            url,
            {
                method: "GET",
                headers: headers,
                cache: "no-store"
            }
        );

        // The list has not changed.
        if (response.status === 304) {

            if (cacheInfo) {
                cacheInfo.textContent =
                    "304 Not Modified - File list unchanged.";
            }

            return;
        }

        if (!response.ok) {
            throw new Error(`Server returned ${response.status}`);
        }

        const data = await response.json();

        listETag = response.headers.get("ETag");

        displayFiles(data.files);

        if (cacheInfo) {
            cacheInfo.textContent =
                `200 OK - File list updated. ${data.files.length} file(s) found.`;
        }

    } catch (error) {

        if (cacheInfo) {
            cacheInfo.textContent =
                `Could not refresh files: ${error.message}`;
        }
    }
}


// --------------------------------------------------
// REQUEST METHOD BODY CONTROL
// --------------------------------------------------

function updateBodyAvailability() {

    if (!methodSelect || !requestBody) {
        return;
    }

    const method = methodSelect.value;

    // Fetch API does not permit request bodies with GET or HEAD.
    // Bodies are enabled for POST, PUT, PATCH, DELETE and OPTIONS.
    const bodyAllowed = !["GET", "HEAD"].includes(method);

    requestBody.disabled = !bodyAllowed;

    if (!bodyAllowed) {
        requestBody.placeholder =
            `${method} requests must not contain a request body.`;
    } else if (method === "DELETE") {
        requestBody.placeholder =
            "Optional: this server deletes the file identified by the URL; the body is ignored.";
    } else if (method === "PATCH") {
        requestBody.placeholder =
            "Enter a patch document. The current server demonstrates PATCH by echoing the request.";
    } else if (method === "OPTIONS") {
        requestBody.placeholder =
            "Optional. Standard OPTIONS testing normally does not require a body.";
    } else {
        requestBody.placeholder =
            `Enter the ${method} request body...`;
    }
}


// --------------------------------------------------
// HEADERS / BODY TAB SWITCHING
// --------------------------------------------------

function activateTab(tabName) {

    tabButtons.forEach((button) => {
        const isActive = button.dataset.tab === tabName;
        button.classList.toggle("active", isActive);
    });

    tabContents.forEach((content) => {
        const isActive = content.id === tabName;
        content.classList.toggle("active", isActive);
    });
}


// --------------------------------------------------
// EVENT LISTENERS
// --------------------------------------------------

if (sendBtn) {
    sendBtn.addEventListener("click", sendRequest);
}

if (uploadBtn) {
    uploadBtn.addEventListener("click", uploadFiles);
}

if (refreshBtn) {
    refreshBtn.addEventListener("click", refreshFiles);
}

if (testStatusBtn) {
    testStatusBtn.addEventListener("click", testStatusCode);
}

tabButtons.forEach((button) => {
    button.addEventListener("click", () => {
        activateTab(button.dataset.tab);
    });
});

if (methodSelect) {
    methodSelect.addEventListener(
        "change",
        updateBodyAvailability
    );
}


// --------------------------------------------------
// INITIALIZATION
// --------------------------------------------------

updateBodyAvailability();

// Load the file list when the page opens.
refreshFiles();

// Check the file list every 2 minutes.
setInterval(refreshFiles, REFRESH_INTERVAL);
