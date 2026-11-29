# Образ генератора навантаження для ЛР4: Locust + matplotlib для аналізу результатів.
FROM python:3.12-slim
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONUNBUFFERED=1
RUN pip install locust==2.47.0 matplotlib==3.11.2
WORKDIR /mnt/locust
EXPOSE 8089
ENTRYPOINT ["locust"]
CMD ["-f", "locustfile.py", "--host", "http://nginx"]
