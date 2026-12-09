"""Independent, local revision execution authority (REVCTRL-02B1)."""
from .service import RevisionService, RevisionError

__all__ = ['RevisionService', 'RevisionError']
