import pytest
from src.core.config import settings
from src.routers import cm_launch as launch_router
from src.cm.core import launch_reminders
from src.services import cm_launch as launch_service


@pytest.fixture
def beta(monkeypatch):
    """Bêta privée, sans maintenance ; e-mails capturés."""
    monkeypatch.setattr(settings, "CM_APP_AVAILABLE", False)
    monkeypatch.setattr(settings, "CM_APP_MAINTENANCE", False)
    monkeypatch.setattr(settings, "CM_APP_MAINTENANCE_FIN", "")
    monkeypatch.setattr(settings, "CM_APP_OPEN_AT", "")
    monkeypatch.setattr(settings, "CM_WAITLIST_START", 478)
    monkeypatch.setattr(settings, "CM_WAITLIST_SHOW_MIN", 2)
    monkeypatch.setattr(settings, "CM_ACCESS_EMAILS", "")
    monkeypatch.setattr(settings, "CM_PLAY_TEST_URL", "https://play.google.com/apps/testing/fr.chapote.cm")
    sent = []
    capture = lambda to, subject, text, **kw: sent.append({"to": to, "subject": subject, "text": text, **kw})  # noqa: E731
    monkeypatch.setattr(launch_router, "send_account_email", capture)
    monkeypatch.setattr(launch_reminders, "send_account_email", capture)
    monkeypatch.setattr(launch_service, "send_account_email", capture)
    return sent
