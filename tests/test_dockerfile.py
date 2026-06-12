from serverchi.engine.detect import detect_project
from serverchi.engine.dockerfile import generate_dockerfile, write_dockerfile


def test_generate_dockerfile(django_repo):
    info = detect_project(django_repo)
    content = generate_dockerfile(info, port=8000)
    assert "FROM python:3.12-slim" in content
    assert "gunicorn mysite.wsgi:application --bind 0.0.0.0:8000" in content
    assert "manage.py migrate --noinput" in content
    assert "collectstatic" in content
    assert "EXPOSE 8000" in content


def test_write_dockerfile_lands_in_project_root(django_repo):
    info = detect_project(django_repo)
    path = write_dockerfile(info, port=8000)
    assert path.name == "Dockerfile.serverchi"
    assert path.parent == django_repo
    assert "FROM python:" in path.read_text()
