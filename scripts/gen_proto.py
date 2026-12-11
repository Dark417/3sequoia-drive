"""Generate 2python/sequoia_proto/ from contracts/proto/**/*.proto. The output is not committed."""
import pathlib
import re
import shutil
import sys

from grpc_tools import protoc

REPO = pathlib.Path(__file__).resolve().parents[1]
PROTO_DIR = REPO / "contracts" / "proto"
OUT = REPO / "2python" / "sequoia_proto"


def generate() -> None:
    protos = sorted(PROTO_DIR.rglob("*.proto"))
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    args = ["protoc", f"-I{PROTO_DIR}", f"--python_out={OUT}", f"--grpc_python_out={OUT}"]
    code = protoc.main([*args, *(str(p.relative_to(PROTO_DIR).as_posix()) for p in protos)])
    if code != 0:
        sys.exit(f"protoc failed (exit {code})")
    for d in [OUT, *(p for p in OUT.rglob("*") if p.is_dir())]:
        (d / "__init__.py").touch()
    # protoc writes `from fleet.v1 import fleet_pb2`; inside the package it must be `from sequoia_proto.fleet.v1 ...`.
    for f in OUT.rglob("*_pb2*.py"):
        text = f.read_text(encoding="utf-8")
        fixed = re.sub(r"^from (\w+(?:\.\w+)*) import (\w+_pb2)", r"from sequoia_proto.\1 import \2", text, flags=re.M)
        f.write_text(fixed, encoding="utf-8")


if __name__ == "__main__":
    generate()
