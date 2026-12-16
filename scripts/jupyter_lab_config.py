from pathlib import Path

import jupyterlab

ROOT = Path(__file__).resolve().parents[1]
LAB_STATIC = str(Path(jupyterlab.__file__).resolve().parent / "static")
c = get_config()  # noqa: F821 - supplied by Jupyter
c.LabApp.static_dir = LAB_STATIC
c.LabApp.templates_dir = LAB_STATIC
c.ServerApp.root_dir = str(ROOT)
c.ServerApp.open_browser = True
c.ServerApp.port = 8888
c.ServerApp.port_retries = 20
