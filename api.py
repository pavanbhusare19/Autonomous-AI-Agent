
import os
import json
import time
import hashlib
import sqlite3
from datetime import datetime, timezone
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, Request, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator
from upstash_redis import Redis

from agent import run_agent

load_dotenv()

# Configuration
RATE_LIMIT = int(os.getenv("RATE_LIMIT", "10"))
RATE_WINDOW = int(os.getenv("RATE_WINDOW", "60"))
CACHE_TTL = int(os.getenv("CACHE_TTL", "3600"))
DATABASE_PATH = os.getenv("DATABASE_PATH", "usage.db")
ADMIN_API_KEY = os.getenv("ADMIN_API_KEY", "")

# Redis connection
redis_client = Redis(
    url=os.getenv("UPSTASH_REDIS_REST_URL"),
    token=os.getenv("UPSTASH_REDIS_REST_TOKEN")
)

# Model pricing
INPUT_PRICE_PER_MILLION = float(
    os.getenv("INPUT_PRICE_PER_MILLION", "0")
)
OUTPUT_PRICE_PER_MILLION = float(
    os.getenv("OUTPUT_PRICE_PER_MILLION", "0")
)

MODEL_NAME = "openai/gpt-oss-120b"


def initialize_database():
    with sqlite3.connect(DATABASE_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS usage_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                model TEXT NOT NULL,
                input_tokens INTEGER NOT NULL,
                output_tokens INTEGER NOT NULL,
                total_tokens INTEGER NOT NULL,
                estimated_cost REAL NOT NULL
            )
        """)


initialize_database()


@asynccontextmanager
async def lifespan(app: FastAPI):
    redis_client.ping()
    yield


app = FastAPI(
    title="ResearchPilot AI Production API",
    version="1.0.0",
    lifespan=lifespan
)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5500",
        "http://127.0.0.1:5500",
        "http://localhost:5501",
        "http://127.0.0.1:5501",
        "https://symphonious-mochi-bcf8f9.netlify.app",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Admin-Key"],
)


# Research request validation
class ResearchRequest(BaseModel):
    goal: str = Field(min_length=5, max_length=2000)

    @field_validator("goal", mode="before")
    @classmethod
    def strip_goal(cls, value):
        if isinstance(value, str):
            return value.strip()
        return value


def get_client_ip(request: Request):
    return request.client.host if request.client else "unknown"


def check_rate_limit(ip: str):
    key = f"rate:{ip}"

    count = redis_client.incr(key)

    if count == 1:
        redis_client.expire(key, RATE_WINDOW)

    if count > RATE_LIMIT:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded. Maximum 10 requests per minute."
        )


def cache_key(goal: str):
    normalized = " ".join(goal.lower().split())
    digest = hashlib.sha256(normalized.encode()).hexdigest()
    return f"research-cache:{digest}"


def save_usage(result):
    """Save actual LLM usage returned by instrumented agent calls."""
    for item in result.get("llm_usage", []):
        input_tokens = item["input_tokens"]
        output_tokens = item["output_tokens"]

        cost = (
            input_tokens * INPUT_PRICE_PER_MILLION
            + output_tokens * OUTPUT_PRICE_PER_MILLION
        ) / 1_000_000

        with sqlite3.connect(DATABASE_PATH) as conn:
            conn.execute("""
                INSERT INTO usage_logs
                (timestamp, model, input_tokens, output_tokens,
                 total_tokens, estimated_cost)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                datetime.now(timezone.utc).isoformat(),
                item["model"],
                input_tokens,
                output_tokens,
                input_tokens + output_tokens,
                cost
            ))


@app.get("/health")
def health():
    redis_client.ping()
    return {
        "status": "healthy",
        "redis": "connected"
    }


@app.post("/api/research")
def research(payload: ResearchRequest, request: Request):
    ip = get_client_ip(request)

    # Apply rate limit before checking cache.
    check_rate_limit(ip)

    key = cache_key(payload.goal)
    cached = redis_client.get(key)

    if cached:
        return {
            "status": "success",
            "cache": "HIT",
            "result": json.loads(cached)
        }

    result = run_agent(payload.goal)

    save_usage(result)

    # Do not cache internal token records.
    public_result = {
        "final_report": result["final_report"],
        "trace": result["trace"]
    }

    redis_client.set(
        key,
        json.dumps(public_result),
        ex=CACHE_TTL
    )

    return {
        "status": "success",
        "cache": "MISS",
        "result": public_result
    }


@app.get("/admin/metrics")
def metrics(x_admin_key: str = Header(default="")):
    if not ADMIN_API_KEY or x_admin_key != ADMIN_API_KEY:
        raise HTTPException(
            status_code=401,
            detail="Unauthorized"
        )

    with sqlite3.connect(DATABASE_PATH) as conn:
        row = conn.execute("""
            SELECT
                COUNT(*),
                COALESCE(SUM(input_tokens), 0),
                COALESCE(SUM(output_tokens), 0),
                COALESCE(SUM(total_tokens), 0),
                COALESCE(SUM(estimated_cost), 0)
            FROM usage_logs
        """).fetchone()

    return {
        "llm_api_calls": row[0],
        "input_tokens": row[1],
        "output_tokens": row[2],
        "total_tokens": row[3],
        "estimated_cost_usd": round(row[4], 8),
        "model": MODEL_NAME
    }
