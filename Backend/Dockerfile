
FROM python:3.12-slim

WORKDIR /app

# Copy the Python server
COPY server.py .

# Create persistent storage directories
RUN mkdir -p /app/uploads

# Expose the Python server port
EXPOSE 5000

# Start the HTTP server
CMD ["python", "-u", "server.py"]
