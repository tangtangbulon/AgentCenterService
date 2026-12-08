import uvicorn

from config import config_manager
from web.WebApp import create_app


def main() -> None:
    host = str(config_manager.get("server.host", "0.0.0.0"))
    port = int(config_manager.get("server.port", 18089))
    workers = int(config_manager.get("server.workers", 1))
    level = str(config_manager.get("server.logger.level", "info")).lower()
    if workers > 1:
        uvicorn.run("web.WebApp:create_app", factory=True, host=host, port=port, workers=workers, log_level=level)
    else:
        uvicorn.run(create_app(), host=host, port=port, log_level=level)


if __name__ == "__main__":
    main()
