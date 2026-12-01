# Serviço de backup: mesmo Postgres do banco (pg_dump/pg_restore na versão certa) + rclone para
# a cópia externa + fuso horário.
FROM postgres:16-alpine
RUN apk add --no-cache rclone tzdata
COPY backup.sh agendar.sh restaurar.sh /backup/
RUN chmod +x /backup/*.sh
ENV BACKUP_DIR=/backups \
    UPLOADS_DIR=/dados/uploads \
    RCLONE_CONFIG=/config/rclone/rclone.conf \
    TZ=America/Fortaleza
ENTRYPOINT []
CMD ["/backup/agendar.sh"]
