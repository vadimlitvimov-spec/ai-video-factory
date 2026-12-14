"""Private infrastructure endpoint for the same database as the panel."""
import os
from fastapi import FastAPI, HTTPException
import psycopg

app = FastAPI(title="Video factory infrastructure", docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
def health():
    try:
        dsn = os.getenv('FACTORY_DSN') or 'dbname=video_factory user=factory'
        with psycopg.connect(dsn, connect_timeout=3) as connection:
            connection.execute("SELECT 1").fetchone()
            worker = connection.execute("""SELECT id, extract(epoch FROM now()-last_seen)::int
                FROM voice_bridge.workers ORDER BY last_seen DESC LIMIT 1""").fetchone()
            queued, review = connection.execute("""SELECT
                count(*) FILTER (WHERE state='queued'),
                count(*) FILTER (WHERE state='needs_review') FROM voice_bridge.jobs""").fetchone()
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Database unavailable") from None
    return {"status": "ok", "database": "ok", "stage": "infrastructure", "production_ready": False,
            "voice_bridge": {"worker_online": bool(worker and worker[1] < 90),
                             "last_seen_seconds_ago": worker[1] if worker else None,
                             "queued": queued, "needs_review": review}}
