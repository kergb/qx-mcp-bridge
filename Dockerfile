FROM alpine:3.20

RUN apk add --no-cache ca-certificates curl unzip bash

WORKDIR /app

CMD ["sh", "-c", "echo 'QX MCP Bridge environment ready'; sleep infinity"]
