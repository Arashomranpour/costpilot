"""Build the Lambda zip with Linux wheels. No Docker needed: every dependency ships wheels."""
import shutil
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).parent
BUILD, ZIP = ROOT / "build", ROOT / "api_lambda.zip"

shutil.rmtree(BUILD, ignore_errors=True)
requirements = ROOT / "build-requirements.txt"
try:
    subprocess.run(["uv", "export", "-q", "--no-dev", "--no-emit-project", "--no-hashes",
                    "--prune", "boto3", "-o", str(requirements)], cwd=ROOT, check=True)
    subprocess.run(["uv", "pip", "install", "-q", "--target", str(BUILD), "--python-version", "3.12",
                    "--python-platform", "x86_64-manylinux2014", "--only-binary", ":all:",
                    "-r", str(requirements)], cwd=ROOT, check=True)
finally:
    requirements.unlink(missing_ok=True)
shutil.copytree(ROOT / "costpilot", BUILD / "costpilot", ignore=shutil.ignore_patterns("__pycache__"))
with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as z:
    for f in sorted(BUILD.rglob("*")):
        if f.is_file() and "__pycache__" not in f.parts:
            # Fixed timestamps keep the hash stable when nothing changed.
            info = zipfile.ZipInfo(f.relative_to(BUILD).as_posix(), (2026, 1, 1, 0, 0, 0))
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            z.writestr(info, f.read_bytes())
print(f"{ZIP.name}: {ZIP.stat().st_size / 1e6:.1f} MB")
