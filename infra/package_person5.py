"""Build a Lambda ZIP without lab handlers, tests, or credentials."""

import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile


def package_sources(root):
    return [root / "app.py"] + [p for directory in ("lambdas", "datasets")
        for p in (root / directory).rglob("*") if p.is_file()
        and "__pycache__" not in p.parts and not p.name.startswith("test_")
        and p.suffix in (".py", ".csv", ".json", ".pem")]


def main():
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="person5-package-") as directory:
        stage = Path(directory)
        if shutil.which("uv"):
            command = ["uv", "pip", "install", "--python-version", "3.12", "--python-platform", "x86_64-manylinux2014"]
        else:
            command = [sys.executable, "-m", "pip", "install", "--python-version", "3.12", "--platform", "manylinux2014_x86_64"]
        subprocess.run(command + ["--only-binary", ":all:", "--target", str(stage), "-r", str(root / "requirements.txt")], check=True)
        for source in package_sources(root):
            target = stage / source.relative_to(root)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        output = root / "build" / "person5-lambda.zip"
        output.parent.mkdir(exist_ok=True)
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            for source in sorted(stage.rglob("*")):
                if source.is_file() and "__pycache__" not in source.parts and source.suffix != ".pyc":
                    archive.write(source, source.relative_to(stage).as_posix())
        checksum = hashlib.sha256(output.read_bytes()).hexdigest()
        output.with_suffix(".sha256").write_text(checksum + "\n", encoding="ascii")
        print(f"Package: {output}\nSHA256: {checksum}")


if __name__ == "__main__":
    main()
