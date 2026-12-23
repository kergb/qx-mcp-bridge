#!/bin/sh
set -eu

mkdir -p /var/run/tailscale

后台启动 Tailscale

tailscaled 
–tun=userspace-networking 
–state=mem: 
–socket=/var/run/tailscale/tailscaled.sock 
–socks5-server=127.0.0.1:1055 &

后台连接 Tailscale，不阻塞 HTTP 服务启动

(
until tailscale –socket=/var/run/tailscale/tailscaled.sock status >/dev/null 2>&1; do
sleep 1
done

if [ -n “${TAILSCALE_AUTHKEY:-}” ]; then
tailscale –socket=/var/run/tailscale/tailscaled.sock up 
–auth-key=”${TAILSCALE_AUTHKEY}” 
–hostname=qx-mcp-bridge
fi
) &

优先启动 HTTP 服务，让 Render 能检测到端口

exec python -u /app/server.py
