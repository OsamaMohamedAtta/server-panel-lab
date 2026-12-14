FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends python3 ffmpeg ca-certificates && rm -rf /var/lib/apt/lists/*
COPY poctest.py /app/
WORKDIR /app
ENTRYPOINT ["python3", "-u", "/app/poctest.py"]
