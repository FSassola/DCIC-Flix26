import atexit
from typing import Callable

from mcp.server.fastmcp import FastMCP
from pymongo.database import Database

from app.config import Settings, load_settings
from app.database import close_database, get_database
from app.tools import register_tools


def create_mcp_server(
    settings: Settings | None = None,
    db_provider: Callable[[], Database] | None = None,
) -> tuple[FastMCP, Settings]:
    """Create and configure the DCIC-Flix26 FastMCP server."""
    cfg = settings or load_settings()
    provider = db_provider or (lambda: get_database(cfg))

    mcp = FastMCP(
        name="dcic-flix26-mcp",
        host=cfg.mcp_host,
        port=cfg.mcp_port,
    )
    register_tools(mcp, provider, cfg)
    return mcp, cfg


def main() -> None:
    atexit.register(close_database)
    mcp, cfg = create_mcp_server()
    mcp.run(transport=cfg.mcp_transport)


if __name__ == "__main__":
    main()
