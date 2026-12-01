#!/bin/sh
# Serviço "backup" do docker-compose: roda backup.sh uma vez por dia, a partir de BACKUP_HORARIO
# (HH:MM, no fuso TZ — America/Fortaleza por padrão). Se o servidor estava desligado no horário,
# o backup do dia sai assim que ele voltar.
#
# Saúde: se o último backup falhou, fica o arquivo BACKUP_DIR/.ultimo-erro (o healthcheck do
# docker-compose.prod.yml acusa "unhealthy" até o próximo backup dar certo).
set -eu

BACKUP_DIR="${BACKUP_DIR:-/backups}"
HORARIO="${BACKUP_HORARIO:-03:30}"
AQUI="$(dirname "$0")"

case "$HORARIO" in
[01][0-9]:[0-5][0-9] | 2[0-3]:[0-5][0-9]) ;;
*)
	echo "BACKUP_HORARIO inválido: '$HORARIO' (use HH:MM, ex.: 03:30)." >&2
	exit 1
	;;
esac

mkdir -p "$BACKUP_DIR"
marca="$BACKUP_DIR/.ultimo-dia"
echo "Backup automático: todo dia a partir das $HORARIO (${TZ:-UTC}), em $BACKUP_DIR."

while true; do
	hoje="$(date +%Y-%m-%d)"
	agora="$(date +%H:%M)"
	feito="$(cat "$marca" 2>/dev/null || true)"
	if [ "$feito" != "$hoje" ] && [ "$(expr "$agora" \>= "$HORARIO")" = 1 ]; then
		if "$AQUI/backup.sh"; then
			echo "$hoje" >"$marca"
			rm -f "$BACKUP_DIR/.ultimo-erro"
		else
			echo "[$(date '+%d/%m/%Y %H:%M')] ERRO: o backup falhou; nova tentativa em 30 min." >&2
			date '+%d/%m/%Y %H:%M' >"$BACKUP_DIR/.ultimo-erro"
			sleep 1800
		fi
	fi
	sleep 30
done
