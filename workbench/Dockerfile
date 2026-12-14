FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1
RUN useradd -m runner && mkdir /app/var && chown runner /app/var
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock
COPY . .
USER runner
CMD ["python","app.py","serve"]
