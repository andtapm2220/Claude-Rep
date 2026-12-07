"""Segundo intento con curl_cffi: solo cuando requests es rechazado (anti-bot) o el certificado falla."""
import pytest
import requests

from jobagent import http as H


class FakeResp:
    status_code = 200
    text = "<html>ok</html>"


def test_bloqueado_usa_segundo_intento(monkeypatch):
    h = H.Http(delay=0)
    monkeypatch.setattr(h, "_get", lambda url, **kw: (_ for _ in ()).throw(H.Blocked("403")))
    monkeypatch.setattr(h, "_como_navegador", lambda url, **kw: FakeResp())
    assert h.text("https://x.bo") == "<html>ok</html>"


def test_certificado_malo_usa_segundo_intento(monkeypatch):
    h = H.Http(delay=0)
    monkeypatch.setattr(h, "_get", lambda url, **kw: (_ for _ in ()).throw(requests.exceptions.SSLError("cert")))
    monkeypatch.setattr(h, "_como_navegador", lambda url, **kw: FakeResp())
    assert h.text("https://x.bo") == "<html>ok</html>"


def test_si_segundo_intento_falla_queda_el_error_original(monkeypatch):
    h = H.Http(delay=0)
    monkeypatch.setattr(h, "_get", lambda url, **kw: (_ for _ in ()).throw(H.Blocked("403")))
    monkeypatch.setattr(h, "_como_navegador", lambda url, **kw: None)
    with pytest.raises(H.Blocked):
        h.text("https://x.bo")
