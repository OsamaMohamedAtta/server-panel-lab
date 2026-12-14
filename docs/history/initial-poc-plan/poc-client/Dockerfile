FROM python:3.12-slim-bookworm
COPY poctest.py /app/poctest.py
USER nobody
ENTRYPOINT ["python3", "-u", "/app/poctest.py"]
CMD ["--help"]
