FROM openbao/openbao:2.7.4
USER root
RUN apk add --no-cache rclone
COPY backup.sh /usr/local/bin/
USER 65534:65534
ENV HOME=/tmp
ENTRYPOINT ["/usr/local/bin/backup.sh"]
