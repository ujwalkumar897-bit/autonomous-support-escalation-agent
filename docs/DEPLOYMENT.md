# Deployment Guide

## Docker Compose
```bash
docker compose up --build -d
```
Set `JWT_SECRET_KEY` to a strong random value (>=32 chars) and `ENV=production` in `.env` before deploying.
