"""scripts/image_stack.py: what the containers of a stack from images are told (P8-F2-T4)."""
import pathlib
import re
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "scripts"))
import image_stack  # noqa: E402


@pytest.mark.parametrize("stack", ["python", "java"])
def test_the_compose_file_gets_every_variable_it_reads(stack):
    text = (REPO / "infra" / "local" / "images.compose.yaml").read_text(encoding="utf-8")
    read = set(re.findall(r"\$\{(\w+)\}", text))
    assert read and read <= set(image_stack.container_env(stack))


@pytest.mark.parametrize("stack, start", [("python", "postgresql+asyncpg://"), ("java", "jdbc:postgresql://")])
def test_the_containers_reach_postgres_by_its_name_in_the_network_never_by_localhost(stack, start):
    env = image_stack.container_env(stack)
    for service in ("USER", "FLEET", "BOOKING", "PAYMENT"):
        url = env[f"{service}_DB_URL"]
        assert url.startswith(start) and "postgres:5432/sequoia_images_" + service.lower() in url
        assert "localhost" not in url


def test_the_host_ports_are_those_of_dev_py_and_the_secret_is_new_each_run():
    assert image_stack.container_env("python")["HTTP_PREFIX"] == "908"
    assert image_stack.container_env("java")["HTTP_PREFIX"] == "808"
    a, b = image_stack.container_env("python")["JWT_SECRET"], image_stack.container_env("python")["JWT_SECRET"]
    assert a != b and len(a) >= 32
