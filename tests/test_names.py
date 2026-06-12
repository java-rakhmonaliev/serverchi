import pytest

from serverchi.engine.names import (
    InvalidAppName,
    name_from_repo_url,
    slugify,
    validate_name,
)


def test_name_from_repo_url():
    assert name_from_repo_url("https://github.com/java-rakhmonaliev/todo") == "todo"
    assert name_from_repo_url("https://github.com/x/My_App.git") == "my-app"
    assert name_from_repo_url("git@github.com:x/blog.git") == "blog"


def test_slugify():
    assert slugify("Hello World_app") == "hello-world-app"
    assert slugify("--weird--") == "weird"
    assert len(slugify("a" * 100)) == 63


def test_validate_rejects_reserved():
    with pytest.raises(InvalidAppName):
        validate_name("api")
    with pytest.raises(InvalidAppName):
        validate_name("traefik")


def test_validate_rejects_bad_labels():
    for bad in ("", "-x", "x-", "UPPER", "has space", "dot.com"):
        with pytest.raises(InvalidAppName):
            validate_name(bad)
    assert validate_name("todo-app") == "todo-app"
