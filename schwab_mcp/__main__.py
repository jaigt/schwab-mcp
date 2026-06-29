"""Entrypoint: `python -m schwab_mcp` runs the stdio MCP server.

Logging goes to STDERR only — stdout is reserved for the MCP protocol on the
stdio transport, so any stray stdout write would corrupt the stream.
"""

import logging
import sys


def main() -> None:
    logging.basicConfig(
        stream=sys.stderr,
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    from .server import mcp

    mcp.run()


if __name__ == "__main__":
    main()
