#!/bin/sh
set -eu

mkdir -p /var/run/tailscale

tailscaled \
  --tun=userspace-networking \
  --state=mem: \
  --socket=/var/run/tailscale/tailscaled.sock \
  --socks5-server=127.0.0.1:1055 &

until tailscale --socket=/var/run/tailscale/tailscaled.sock status >/dev/null 2>&1; do
  sleep 1
done

tailscale --socket=/var/run/tailscale/tailscaled.sock up \
  --auth-key="${TAILSCALE_AUTHKEY}" \
  --hostname=qx-mcp-bridge

python -u /app/server.py
