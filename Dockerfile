FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

# Simulation kursfremd (IoP PrintFarm)
COPY printfarm ./printfarm

# eigene Agenten und Modell (Phase 1 und 2)
COPY features.py assistant.py predictor_agent.py maintenance_agent.py ./
COPY models ./models

# CSV-Logs und Datensätze landen hier (Ordner ./data auf dem Host einhängen)
VOLUME /data
EXPOSE 4840

ENTRYPOINT ["python", "-m", "printfarm"]
CMD ["serve", "--endpoint", "opc.tcp://0.0.0.0:4840/printfarm", "--speed", "2", "--data-dir", "/data"]
