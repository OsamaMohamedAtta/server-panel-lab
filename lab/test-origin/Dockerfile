FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core python3 \
 && rm -rf /var/lib/apt/lists/*
COPY catalog.py make_media.py /app/
# Generates ~250 MB of synthetic test media once, at build time (a few minutes).
ARG MEDIA_SCALE=1.0
RUN MEDIA_SCALE=${MEDIA_SCALE} python3 /app/make_media.py && chmod -R a+rX /media
COPY origin.py /app/
USER nobody
EXPOSE 8080
CMD ["python3", "-u", "/app/origin.py"]
