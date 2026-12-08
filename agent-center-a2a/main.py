import argparse
from pathlib import Path

import uvicorn

from ac_core.config import ConfigManager
from a2a_service.app import ALL_SLUGS, create_a2a_app


def parse_args():
    p = argparse.ArgumentParser(description="AgentCenter A2A Server")
    p.add_argument("--agent", choices=ALL_SLUGS, default=None, help="Run only one agent slug")
    p.add_argument("--port", type=int, default=None, help="Override listen port")
    return p.parse_args()


if __name__ == "__main__":
    args = parse_args()
    cfg = ConfigManager.from_yaml(Path(__file__).resolve().parent / "application.yml")
    slugs = (args.agent,) if args.agent else ALL_SLUGS
    app = create_a2a_app(slugs=slugs)
    port = args.port or int(cfg.get("server.port", 3600))
    host = str(cfg.get("server.host", "0.0.0.0"))
    uvicorn.run(app, host=host, port=port, log_level=str(cfg.get("server.logger.level", "info")).lower())
