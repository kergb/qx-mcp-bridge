FROM python:3.12-alpine

WORKDIR /app

COPY server.py .

EXPOSE 10000

CMD ["python", "-u", "server.py"]
