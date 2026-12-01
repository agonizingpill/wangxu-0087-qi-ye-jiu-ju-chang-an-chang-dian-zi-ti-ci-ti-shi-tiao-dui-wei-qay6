"""Shared pytest configuration: point the app at a local throwaway database."""
import os

os.environ.setdefault("DATABASE_URL", "postgresql://wangxu@/wangxu?host=/tmp&port=15432")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("PROJECT_ID", "test-0087")
os.environ.setdefault("JWT_SECRET", "test-secret-at-least-32-characters-long")
