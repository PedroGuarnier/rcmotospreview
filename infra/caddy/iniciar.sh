#!/bin/sh
# Tira os nomes (hosts) de SITE_URL e SISTEMA_URL e sobe o Caddy com eles.
#   SITE_URL=https://rcmotos.com.br  →  rcmotos.com.br e www.rcmotos.com.br
#   SISTEMA_URL=https://sistema.rcmotos.com.br  →  sistema.rcmotos.com.br
set -eu

host() {
	printf '%s' "$1" | sed -E 's#^[A-Za-z]+://##; s#[/:?].*$##' | tr 'A-Z' 'a-z'
}

SITE_HOST="$(host "${SITE_URL:-}")"
SISTEMA_HOST="$(host "${SISTEMA_URL:-}")"
if [ -z "$SITE_HOST" ] || [ -z "$SISTEMA_HOST" ]; then
	echo "Defina SITE_URL e SISTEMA_URL no .env (ex.: https://rcmotos.com.br e https://sistema.rcmotos.com.br)." >&2
	exit 1
fi
case "$SITE_HOST" in
www.*)
	echo "Use SITE_URL sem www (o www redireciona para ele): $SITE_URL" >&2
	exit 1
	;;
esac
if [ -z "${CADDY_EMAIL:-}" ]; then
	echo "Defina CADDY_EMAIL no .env (e-mail da loja para avisos do certificado HTTPS)." >&2
	exit 1
fi
export SITE_HOST SISTEMA_HOST
echo "HTTPS para: $SITE_HOST, www.$SITE_HOST e $SISTEMA_HOST"
exec caddy run --config /etc/caddy/Caddyfile --adapter caddyfile
