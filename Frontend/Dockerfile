
FROM nginx:alpine

# Remove default Nginx website
RUN rm -rf /usr/share/nginx/html/*

# Copy frontend files
COPY . /usr/share/nginx/html/

# Replace default Nginx configuration
COPY nginx.conf /etc/nginx/nginx.conf

EXPOSE 8085

CMD ["nginx", "-g", "daemon off;"]
