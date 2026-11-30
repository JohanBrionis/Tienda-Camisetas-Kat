import argparse
import json
import secrets
import socket
import tempfile
import webbrowser
from pathlib import Path
from threading import Event, Thread

import uvicorn
from fastapi.responses import HTMLResponse

from identidad_co.app import create_app
from identidad_co.cli import execute
from identidad_co.config import Settings
from identidad_co.storage import Store


def announce_when_listening(server: uvicorn.Server, url: str, stopped: Event, open_browser: bool) -> None:
    while not server.started:
        if stopped.wait(0.1):
            return
    if stopped.is_set():
        return

    print(f"Demostracion disponible en {url}", flush=True)
    print("Deja esta ventana abierta mientras usas la aplicacion.", flush=True)
    if not open_browser:
        return

    try:
        opened = webbrowser.open(url)
    except (OSError, webbrowser.Error):
        opened = False
    if not opened:
        print(f"Abre esta direccion en tu navegador: {url}", flush=True)


def main():
    parser = argparse.ArgumentParser(description="Demostracion local de Identidad Colombia")
    parser.add_argument("--sin-abrir", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="identidad-colombia-") as directory:
        path = Path(directory) / "demo.sqlite3"
        settings = Settings(f"sqlite:///{path.as_posix()}", secrets.token_bytes(32))
        store = Store(settings)
        try:
            demo = execute(store, argparse.Namespace(action="demo"))
        finally:
            store.engine.dispose()

        app = create_app(settings)
        initial_values = {key: demo[key] for key in ("api_key", "numero_documento", "autorizacion_id")}
        template = Path(__file__).with_name("demo.html").read_text(encoding="utf-8")
        demo_html = template.replace("__VALORES_DEMO__", json.dumps(initial_values))

        @app.get("/demo", include_in_schema=False)
        def preview():
            return HTMLResponse(demo_html)

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            try:
                listener.bind(("127.0.0.1", 8767))
            except OSError:
                listener.bind(("127.0.0.1", 0))
            url = f"http://127.0.0.1:{listener.getsockname()[1]}/demo"
            server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="warning"))
            stopped = Event()
            print("Iniciando el servidor local...", flush=True)
            Thread(
                target=announce_when_listening, args=(server, url, stopped, not args.sin_abrir), daemon=True,
            ).start()
            try:
                server.run(sockets=[listener])
            except KeyboardInterrupt:
                pass
            finally:
                stopped.set()


if __name__ == "__main__":
    main()
