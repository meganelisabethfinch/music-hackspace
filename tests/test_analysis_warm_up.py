"""The analysis models load in the background from /session (services/improv/analyse.py start_warm_up), once."""
import threading

import pytest

from services.improv import analyse


@pytest.fixture
def fresh(monkeypatch):
    """No warm-up started yet, and a warm_up that records its calls and waits until released."""
    monkeypatch.setattr(analyse, "_warm_thread", None)
    calls, release = [], threading.Event()

    def fake_warm_up():
        calls.append(1)
        release.wait(5)

    monkeypatch.setattr(analyse, "warm_up", fake_warm_up)
    yield calls, release
    release.set()
    if analyse._warm_thread:
        analyse._warm_thread.join(5)


def test_starts_once_however_often_it_is_asked(fresh):
    calls, release = fresh
    for _ in range(5):
        analyse.start_warm_up()
    release.set()
    analyse.wait_for_warm_up()
    assert calls == [1]


def test_an_analysis_waits_for_a_warm_up_in_progress(fresh):
    calls, release = fresh
    analyse.start_warm_up()
    waited = threading.Thread(target=analyse.wait_for_warm_up)
    waited.start()
    waited.join(0.2)
    assert waited.is_alive()  # still loading: the analysis waits instead of loading the models a second time
    release.set()
    waited.join(5)
    assert not waited.is_alive()


def test_a_failed_warm_up_is_logged_not_raised(monkeypatch, caplog):
    monkeypatch.setattr(analyse, "_warm_thread", None)
    monkeypatch.setattr(analyse, "warm_up", lambda: (_ for _ in ()).throw(RuntimeError("no WASABI data")))
    analyse.start_warm_up()
    analyse.wait_for_warm_up()
    assert "could not preload" in caplog.text


def test_the_session_page_starts_the_warm_up(monkeypatch):
    import app as app_module
    from services import improv

    started = []
    monkeypatch.setattr(improv, "start_warm_up", lambda: started.append(1))
    monkeypatch.setattr(app_module.importlib.util, "find_spec", lambda name: object())
    app_module.app.test_client().get("/session")
    assert started == [1]
