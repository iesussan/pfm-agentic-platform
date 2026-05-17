"""Entry point — ``uvicorn main:app``."""

from framework.api.server import app  # noqa: F401


def main() -> None:
    import uvicorn

    from framework.config import get_settings

    s = get_settings()
    uvicorn.run("main:app", host=s.api_host, port=s.api_port, log_level=s.log_level.lower())


if __name__ == "__main__":
    main()
