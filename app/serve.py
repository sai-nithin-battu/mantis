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

from app.access import AccessConfigurationError, validate_launch


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Read the bind address. The default is loopback on port 8000."""
    parser = argparse.ArgumentParser(description="Start the Mantis API.")
    parser.add_argument(
        "--host",
        default=(os.getenv("MANTIS_BIND") or "127.0.0.1").strip(),
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("MANTIS_PORT") or "8000"),
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    """Validate the launch, then start one Uvicorn process."""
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
