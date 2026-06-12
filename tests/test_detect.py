import pytest

from serverchi.engine.detect import DetectionError, detect_project, parse_env_example


def test_happy_path(django_repo):
    info = detect_project(django_repo)
    assert info.wsgi_module == "mysite.wsgi"
    assert info.python_version == "3.12"
    assert info.warnings == []
    assert info.needs_database is False


def test_missing_manage_py(tmp_path):
    (tmp_path / "requirements.txt").write_text("django\n")
    with pytest.raises(DetectionError, match="manage.py"):
        detect_project(tmp_path)


def test_manage_py_in_subdir_is_suggested(tmp_path):
    sub = tmp_path / "backend"
    sub.mkdir()
    (sub / "manage.py").write_text("")
    with pytest.raises(DetectionError, match="--dir=backend"):
        detect_project(tmp_path)


def test_subdir_deploy(django_repo, tmp_path):
    import shutil

    repo = tmp_path / "monorepo"
    shutil.copytree(django_repo, repo / "backend")
    info = detect_project(repo, subdir="backend")
    assert info.wsgi_module == "mysite.wsgi"


def test_missing_requirements(django_repo):
    (django_repo / "requirements.txt").unlink()
    with pytest.raises(DetectionError, match="pip freeze > requirements.txt"):
        detect_project(django_repo)


def test_poetry_project_gets_tailored_message(django_repo):
    (django_repo / "requirements.txt").unlink()
    (django_repo / "poetry.lock").write_text("")
    with pytest.raises(DetectionError, match="poetry export"):
        detect_project(django_repo)


def test_django_missing_from_requirements_warns(django_repo):
    (django_repo / "requirements.txt").write_text("requests==2.32\n")
    info = detect_project(django_repo)
    assert any("Django is missing" in w for w in info.warnings)


def test_python_version_detection(django_repo):
    (django_repo / ".python-version").write_text("3.11.9\n")
    assert detect_project(django_repo).python_version == "3.11"
    # Unsupported version falls back to default
    (django_repo / ".python-version").write_text("2.7\n")
    assert detect_project(django_repo).python_version == "3.12"


def test_env_example_detection(django_repo):
    (django_repo / ".env.example").write_text(
        "# comment\nSECRET_KEY=changeme\nexport DEBUG=False\nDATABASE_URL=\n\nbad line\n"
    )
    info = detect_project(django_repo)
    assert info.env_vars_expected == ["SECRET_KEY", "DEBUG", "DATABASE_URL"]
    assert info.needs_database is True


def test_needs_database_from_requirements(django_repo):
    (django_repo / "requirements.txt").write_text("Django==5.0\npsycopg2-binary\n")
    assert detect_project(django_repo).needs_database is True


def test_parse_env_example(tmp_path):
    f = tmp_path / ".env.example"
    f.write_text("A=1\n#B=2\nC = 3\n123BAD=x\n")
    assert parse_env_example(f) == ["A", "C"]
