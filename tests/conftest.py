import os
import tempfile
from pathlib import Path

# Must be set before any serverchi import — settings load at import time.
_tmp = Path(tempfile.mkdtemp(prefix="serverchi-test-"))
os.environ.setdefault("SERVERCHI_DATABASE_URL", f"sqlite:///{_tmp / 'test.db'}")
os.environ.setdefault("SERVERCHI_WORK_DIR", str(_tmp / "workspace"))

import pytest


@pytest.fixture
def django_repo(tmp_path: Path) -> Path:
    """A minimal fake Django repo layout."""
    (tmp_path / "manage.py").write_text("#!/usr/bin/env python\n")
    (tmp_path / "requirements.txt").write_text("Django==5.0\ngunicorn\n")
    pkg = tmp_path / "mysite"
    pkg.mkdir()
    (pkg / "settings.py").write_text("SECRET_KEY = 'x'\n")
    (pkg / "wsgi.py").write_text("application = None\n")
    return tmp_path
