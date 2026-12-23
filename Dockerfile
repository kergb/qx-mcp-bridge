FROM tailscale/tailscale:stable AS tailscale

FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y ca-certificates iptables && rm -rf /var/lib/apt/lists/*

COPY --from=tailscale /usr/local/bin/tailscale /usr/local/bin/tailscale
COPY --from=tailscale /usr/local/bin/tailscaled /usr/local/bin/tailscaled

COPY server.py .
COPY start.sh .

RUN chmod +x start.sh

EXPOSE 10000

CMD ["/app/start.sh"]
