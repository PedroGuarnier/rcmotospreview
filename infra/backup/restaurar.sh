#!/bin/sh
# Restaura um backup feito por backup.sh.
#
#   restaurar.sh PASTA [--banco NOME] [--arquivos DESTINO] [--substituir]
#
#   PASTA          a pasta do backup (ex.: /backups/diarios/2026-12-01_0330)
#   --banco NOME   restaura o banco em NOME. Sem --substituir, NOME não pode existir: é criado
#                  vazio (o jeito seguro de conferir um backup sem mexer no banco em uso).
#   --arquivos D   extrai os arquivos em D (no servidor: /dados, com uploads/, comprovantes/ e
#                  documentos/). Sem --substituir, D não pode ter nenhum arquivo.
#   --substituir   apaga o conteúdo atual do banco/pasta de destino antes (recuperação de
#                  desastre: servidor novo ou banco perdido). PARE a api e o tarefas antes.
#
# Conexão pelas variáveis padrão do Postgres (PGHOST, PGUSER, PGPASSWORD...). No servidor:
#   docker compose stop api tarefas web
#   docker compose exec backup /backup/restaurar.sh /backups/diarios/<data> \
#       --banco rcmotos --arquivos /dados --substituir
#   docker compose up -d
# A API aplica sozinha as migrações que faltarem (backup de versão anterior funciona).
set -eu

uso() {
	sed -n '2,18p' "$0" | sed 's/^# \{0,1\}//'
	exit 2
}

[ $# -ge 1 ] || uso
PASTA="$1"
shift
BANCO=""
ARQUIVOS=""
SUBSTITUIR=0
while [ $# -gt 0 ]; do
	case "$1" in
	--banco) BANCO="${2:?}"; shift 2 ;;
	--arquivos) ARQUIVOS="${2:?}"; shift 2 ;;
	--substituir) SUBSTITUIR=1; shift ;;
	*) uso ;;
	esac
done
[ -n "$BANCO$ARQUIVOS" ] || {
	echo "Diga o que restaurar: --banco NOME e/ou --arquivos PASTA." >&2
	exit 2
}

log() { printf '[%s] %s\n' "$(date '+%d/%m/%Y %H:%M:%S')" "$*"; }

[ -f "$PASTA/banco.dump" ] || {
	echo "Não achei $PASTA/banco.dump: é uma pasta de backup?" >&2
	exit 1
}
log "Conferindo a integridade (SHA256SUMS)..."
(cd "$PASTA" && sha256sum -c SHA256SUMS)

if [ -n "$BANCO" ]; then
	existe="$(psql -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = '$BANCO'")"
	if [ "$existe" = 1 ] && [ "$SUBSTITUIR" != 1 ]; then
		echo "O banco $BANCO já existe. Use outro nome ou --substituir (apaga o conteúdo dele)." >&2
		exit 1
	fi
	if [ "$existe" != 1 ]; then
		log "Criando o banco $BANCO..."
		createdb "$BANCO"
	fi
	limpar=""
	[ "$SUBSTITUIR" = 1 ] && limpar="--clean --if-exists"
	log "Restaurando o banco em $BANCO..."
	# shellcheck disable=SC2086
	pg_restore --dbname="$BANCO" --no-owner --no-privileges --exit-on-error --single-transaction \
		$limpar "$PASTA/banco.dump"
	log "Banco restaurado. Contagem das principais tabelas:"
	psql -d "$BANCO" -P pager=off -c "
		SELECT 'usuarios' AS tabela, count(*) FROM usuarios
		UNION ALL SELECT 'veiculos', count(*) FROM veiculos
		UNION ALL SELECT 'vendas', count(*) FROM vendas
		UNION ALL SELECT 'clientes', count(*) FROM clientes
		UNION ALL SELECT 'parcelas', count(*) FROM parcelas
		UNION ALL SELECT 'audit_log', count(*) FROM audit_log"
fi

if [ -n "$ARQUIVOS" ]; then
	if [ ! -f "$PASTA/arquivos.tar.gz" ]; then
		echo "Este backup não tem arquivos.tar.gz (a pasta de arquivos não existia)." >&2
		exit 1
	fi
	mkdir -p "$ARQUIVOS"
	if [ -n "$(find "$ARQUIVOS" -type f | head -n 1)" ]; then
		if [ "$SUBSTITUIR" != 1 ]; then
			echo "A pasta $ARQUIVOS tem arquivos. Use outra ou --substituir." >&2
			exit 1
		fi
		log "Apagando o conteúdo atual de $ARQUIVOS..."
		# As pastas de primeiro nível podem ser volumes montados: esvazia sem remover a pasta.
		for item in "$ARQUIVOS"/* "$ARQUIVOS"/.[!.]*; do
			[ -e "$item" ] || continue
			if [ -d "$item" ]; then find "$item" -mindepth 1 -delete; else rm -f "$item"; fi
		done
	fi
	log "Extraindo fotos, comprovantes e documentos em $ARQUIVOS..."
	tar -C "$ARQUIVOS" -xzf "$PASTA/arquivos.tar.gz"
	log "Arquivos restaurados: $(find "$ARQUIVOS" -type f | wc -l) arquivos."
fi
log "Restauração concluída."
