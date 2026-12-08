from pathlib import Path
import uvicorn

from ac_core.config import ConfigManager
from mcp_service.app import create_mcp_app

if __name__ == "__main__":
    cfg = ConfigManager.from_yaml(Path(__file__).resolve().parent / "application.yml")
    app = create_mcp_app()
    uvicorn.run(
        app,
        host=str(cfg.get("server.host", "0.0.0.0")),
        port=int(cfg.get("server.port", 18099)),
        log_level=str(cfg.get("server.logger.level", "info")).lower(),
    )
