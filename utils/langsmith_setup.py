"""LangSmith tracing configuration."""

import os
from dotenv import load_dotenv

load_dotenv()


def setup_langsmith():
    """Configure LangSmith tracing environment variables."""
    os.environ.setdefault("LANGCHAIN_TRACING_V2", os.getenv("LANGCHAIN_TRACING_V2", "true"))
    os.environ.setdefault("LANGSMITH_API_KEY", os.getenv("LANGSMITH_API_KEY", ""))
    os.environ.setdefault("LANGSMITH_PROJECT", os.getenv("LANGSMITH_PROJECT", "uc2-benefits-agent"))

    if not os.environ.get("LANGSMITH_API_KEY"):
        print("WARNING: LANGSMITH_API_KEY not set — tracing will be disabled")
        os.environ["LANGCHAIN_TRACING_V2"] = "false"
