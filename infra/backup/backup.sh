#!/bin/sh
# Faz UM backup agora: banco (pg_dump) + arquivos (fotos, comprovantes e documentos).
#
#   BACKUP_DIR/diarios/AAAA-MM-DD_HHMM/
#       banco.dump           pg_dump em formato "custom" (compactado; restaura com pg_restore)
#       arquivos.tar.gz      a pasta de dados inteira: uploads/ (fotos), comprovantes/ (das
#                            despesas) e documentos/ (CRLV, CNH, contratos)
#       SHA256SUMS           conferência de integridade
#       LEIA-ME.txt          de onde veio e como restaurar
#
# Retenção: os diários mais novos (BACKUP_MANTER_DIARIOS), um por semana (BACKUP_MANTER_SEMANAIS)
# e um por mês (BACKUP_MANTER_MENSAIS). Semanais e mensais são links (hard links) para o mesmo
# diário: não ocupam espaço a mais enquanto o diário ainda existe.
#
# Cópia para fora do servidor (recomendado): BACKUP_RCLONE_DESTINO (ex.: "loja-drive:rcmotos")
# com o rclone configurado em RCLONE_CONFIG (ver DEPLOY.md). Só copia; nunca apaga lá.
#
# Conexão com o banco pelas variáveis padrão do Postgres: PGHOST, PGPORT, PGUSER, PGPASSWORD,
# PGDATABASE. Roda no serviço "backup" do docker-compose (agendar.sh chama este script todo dia)
# ou à mão: docker compose exec backup /backup/backup.sh
set -eu

BACKUP_DIR="${BACKUP_DIR:-/backups}"
# Pasta com os três volumes de arquivos montados (uploads, comprovantes e documentos).
ARQUIVOS_DIR="${ARQUIVOS_DIR:-/dados}"
MANTER_DIARIOS="${BACKUP_MANTER_DIARIOS:-7}"
MANTER_SEMANAIS="${BACKUP_MANTER_SEMANAIS:-4}"
MANTER_MENSAIS="${BACKUP_MANTER_MENSAIS:-6}"
DESTINO="${BACKUP_RCLONE_DESTINO:-}"

log() { printf '[%s] %s\n' "$(date '+%d/%m/%Y %H:%M:%S')" "$*"; }

carimbo="$(date +%Y-%m-%d_%H%M)"
mkdir -p "$BACKUP_DIR/diarios" "$BACKUP_DIR/semanais" "$BACKUP_DIR/mensais"
pasta="$BACKUP_DIR/diarios/$carimbo"
if [ -e "$pasta" ]; then
	log "Já existe um backup deste minuto ($carimbo). Nada a fazer."
	exit 0
fi
tmp="$BACKUP_DIR/.em-andamento-$carimbo"
rm -rf "$tmp"
mkdir -p "$tmp"
trap 'rm -rf "$tmp"' EXIT

log "Backup $carimbo: banco ${PGDATABASE:-?} em ${PGHOST:-localhost}..."
pg_dump --format=custom --compress=6 --no-owner --no-privileges --file "$tmp/banco.dump"
# Confere se o arquivo abre (lista o conteúdo sem restaurar nada).
pg_restore --list "$tmp/banco.dump" >/dev/null

if [ -d "$ARQUIVOS_DIR" ]; then
	for sub in uploads comprovantes documentos; do
		[ -d "$ARQUIVOS_DIR/$sub" ] || log "AVISO: $ARQUIVOS_DIR/$sub não existe (volume não montado?)."
	done
	log "Arquivos: $ARQUIVOS_DIR..."
	tar -C "$ARQUIVOS_DIR" -czf "$tmp/arquivos.tar.gz" .
	gzip -t "$tmp/arquivos.tar.gz"
else
	log "AVISO: pasta de arquivos $ARQUIVOS_DIR não existe; backup só do banco."
fi

cat >"$tmp/LEIA-ME.txt" <<EOF
RC Motos Digital — backup de $(date '+%d/%m/%Y %H:%M') ($(date +%Z))
Banco: ${PGDATABASE:-?} ($(pg_dump --version))
Arquivos: ${ARQUIVOS_DIR} (uploads, comprovantes e documentos)

Para restaurar (ver DEPLOY.md, "Backup e restauração"):
  infra/backup/restaurar.sh <esta pasta> --banco <banco novo> --arquivos <pasta>
EOF

(cd "$tmp" && sha256sum ./* >SHA256SUMS)
trap - EXIT
mv "$tmp" "$pasta"
tamanho="$(du -sh "$pasta" | cut -f1)"
log "Backup pronto: $pasta ($tamanho)."

# Cópia em semanais/ e mensais/ por hard link (mesmo disco, sem ocupar espaço a mais).
ligar() {
	mkdir -p "$2"
	for arquivo in "$1"/*; do
		ln "$arquivo" "$2/" 2>/dev/null || cp -p "$arquivo" "$2/"
	done
}
# Um semanal se não houver nenhum dos últimos 7 dias; um mensal se não houver nenhum deste mês.
if [ -z "$(find "$BACKUP_DIR/semanais" -mindepth 1 -maxdepth 1 -type d -mtime -7 2>/dev/null)" ]; then
	ligar "$pasta" "$BACKUP_DIR/semanais/$carimbo"
	log "Guardado também como semanal."
fi
if ! ls "$BACKUP_DIR/mensais" | grep -q "^$(date +%Y-%m)-"; then
	ligar "$pasta" "$BACKUP_DIR/mensais/$carimbo"
	log "Guardado também como mensal."
fi

# Apaga os mais antigos de cada tipo (os nomes ordenam por data).
podar() {
	ls -1 "$BACKUP_DIR/$1" | sort -r | tail -n "+$(($2 + 1))" | while read -r velho; do
		rm -rf "${BACKUP_DIR:?}/$1/$velho"
		log "Removido $1/$velho (retenção: $2)."
	done
}
podar diarios "$MANTER_DIARIOS"
podar semanais "$MANTER_SEMANAIS"
podar mensais "$MANTER_MENSAIS"

if [ -n "$DESTINO" ]; then
	if command -v rclone >/dev/null 2>&1; then
		log "Copiando para fora do servidor: $DESTINO/$carimbo ..."
		rclone copy "$pasta" "$DESTINO/$carimbo" --immutable
		log "Cópia externa concluída."
	else
		log "ERRO: BACKUP_RCLONE_DESTINO definido, mas o rclone não está instalado."
		exit 1
	fi
fi
