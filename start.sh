#!/bin/sh
set -eu

mkdir -p /var/run/tailscale

echo "Starting Tailscale daemon..."

tailscaled \
  --tun=userspace-networking \
  --state=mem: \
  --socket=/var/run/tailscale/tailscaled.sock \
  --socks5-server=127.0.0.1:1055 &

echo "Waiting for Tailscale daemon..."

until tailscale --socket=/var/run/tailscale/tailscaled.sock status >/dev/null 2>&1; do
  sleep 1
done

if [ -z "${TAILSCALE_AUTHKEY:-}" ]; then
  echo "ERROR: TAILSCALE_AUTHKEY is empty"
  exit 1
fi

echo "Logging into Tailscale..."

tailscale --socket=/var/run/tailscale/tailscaled.sock up \
  --auth-key="${TAILSCALE_AUTHKEY}" \
  --hostname=qx-mcp-bridge

echo "Tailscale status:"
tailscale --socket=/var/run/tailscale/tailscaled.sock status

echo "Starting QX MCP bridge..."

exec python -u /app/server.py
