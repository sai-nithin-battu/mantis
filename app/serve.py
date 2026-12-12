"""Supported process launcher.

``python -m app.serve`` checks the operating mode and the bind address, then
starts Uvicorn. Local mode listens on loopback only. Network mode also
requires an acceptable shared secret before the socket opens.

Starting Uvicorn yourself, or pointing another ASGI server at ``app.main:app``,
does not run ``validate_launch``. This module cannot see or change that bind.
"""

from __future__ import annotations

import argparse
import os

from app.access import AccessConfigurationError, exposure, on_azure, on_render, validate_launch


def default_host() -> str:
    """Bind address for this process.

    ``MANTIS_BIND`` wins. On Render, network mode listens on every interface
    so the platform proxy can connect. Local mode stays on loopback.
    """
    configured = (os.getenv("MANTIS_BIND") or "").strip()
    if configured:
        return configured
    if (on_render() or on_azure()) and exposure() in {"network", "demo"}:
        return "0.0.0.0"
    return "127.0.0.1"


def default_port() -> int:
    """Listen port. ``MANTIS_PORT`` wins, then Render's ``PORT``, then 8000."""
    raw = (os.getenv("MANTIS_PORT") or os.getenv("PORT") or "8000").strip()
    try:
        return int(raw)
    except ValueError as exc:
        raise AccessConfigurationError("The port must be an integer.") from exc


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Read the bind address. The default is loopback on port 8000."""
    parser = argparse.ArgumentParser(description="Start the Mantis API.")
    parser.add_argument("--host", default=default_host())
    parser.add_argument("--port", type=int, default=default_port())
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    """Validate the launch, then start one Uvicorn process."""
    if (on_render() or on_azure()) and exposure() == "local":
        raise AccessConfigurationError(
            "This platform publishes the process on the internet. "
            "Set MANTIS_EXPOSURE=demo for the public desk, or network with "
            "MANTIS_API_TOKEN from secrets.token_urlsafe(32). "
            "Local mode only binds to loopback, "
            "which the platform proxy cannot reach. Refusing to start."
        )
    args = parse_args(argv)
    if args.port < 1 or args.port > 65535:
        raise AccessConfigurationError("The port must be between 1 and 65535.")
    validate_launch(args.host)
    import uvicorn

    # Access logs include the request line. This launcher turns them off so a
    # query string cannot land in Uvicorn's log. Direct Uvicorn is unchanged.
    uvicorn.run(
        "app.main:app",
        host=args.host,
        port=args.port,
        factory=False,
        access_log=False,
    )


if __name__ == "__main__":
    main()
