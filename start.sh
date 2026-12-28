#!/bin/sh
set -eu

mkdir -p /var/run/tailscale

echo "Starting Tailscale daemon..."

tailscaled \
  --tun=userspace-networking \
  --state=mem: \
  --socket=/var/run/tailscale/tailscaled.sock \
  --socks5-server=127.0.0.1:1055 &

echo "Waiting for Tailscale socket..."

until [ -S /var/run/tailscale/tailscaled.sock ]; do
  sleep 1
done

sleep 2

if [ -z "${TAILSCALE_AUTHKEY:-}" ]; then
  echo "ERROR: TAILSCALE_AUTHKEY is empty"
  exit 1
fi

echo "Starting Tailscale login in background..."

(
  tailscale --socket=/var/run/tailscale/tailscaled.sock up \
    --auth-key="${TAILSCALE_AUTHKEY}" \
    --hostname=qx-mcp-bridge \
    || echo "WARNING: Tailscale login failed"
) &

echo "Starting QX MCP bridge..."

exec python -u /app/server.py
