"""El token de GitHub que vigia_pc.py pone en la URL del push no debe aparecer en los mensajes de error."""
import importlib.util
import subprocess
from pathlib import Path

import pytest


def _cargar(nombre):
    spec = importlib.util.spec_from_file_location(nombre, Path(__file__).parents[1] / "tools" / f"{nombre}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.mark.parametrize("nombre", ["vigia_pc", "facebook_local"])
def test_el_error_de_git_no_filtra_el_token(nombre, monkeypatch):
    m = _cargar(nombre)
    token = "ghp_SECRETO123"
    url = f"https://x-access-token:{token}@github.com/andtapm2220/Claude-Rep.git"
    fallo = subprocess.CompletedProcess([], 1, stdout="", stderr=f"fatal: unable to access '{url}': 403")
    monkeypatch.setattr(m.subprocess, "run", lambda *a, **k: fallo)
    with pytest.raises(RuntimeError) as e:
        m.git("push", url, "rama")
    assert token not in str(e.value)
    assert "x-access-token:***@" in str(e.value)
