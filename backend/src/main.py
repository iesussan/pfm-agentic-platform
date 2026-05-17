"""Entry point — `uv run python src/main.py` o `uvicorn main:app`."""

from framework.api.server import app  # noqa: F401


def main() -> None:
    import uvicorn

    from framework.config import get_settings

    s = get_settings()
    uvicorn.run(
        "main:app",
        host=s.api.host,
        port=s.api.port,
        log_level=s.app.log_level.lower(),
    )


if __name__ == "__main__":
    main()
