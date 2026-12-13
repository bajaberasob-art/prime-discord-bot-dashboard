"""One-time, explicit installation of pinned P1 CPU assets; no model execution."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import tarfile
import tempfile
import urllib.request

MIB = 1024 * 1024
MODEL_NAME = "Qwen_Qwen3.5-0.8B-Q4_K_M.gguf"
MODEL_REVISION = "167243f271bba42ffec2e50e982cb3614d6a0b05"
MODEL_SHA = "fb044e93939a70469c905781334f5de1e6c8b608ced6cbc8c9249bd4127d9526"
MODEL_URL = ("https://huggingface.co/bartowski/Qwen_Qwen3.5-0.8B-GGUF/resolve/"
             + MODEL_REVISION + "/" + MODEL_NAME)
RELEASE = "b13170"
ASSET = "llama-b13170-bin-ubuntu-x64.tar.gz"
RELEASE_API = "https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/" + RELEASE
ASSET_URL = "https://github.com/ggml-org/llama.cpp/releases/download/" + RELEASE + "/" + ASSET
MAX_ARCHIVE = 256 * MIB
MAX_EXTRACTED = 512 * MIB


def request(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={
        "User-Agent": "PRIME-P1-installer/1.0", "Accept": "application/json" if url == RELEASE_API else "*/*"
    }), timeout=30)


def runtime_digest():
    with request(RELEASE_API) as response:
        data = json.loads(response.read(4 * MIB))
    if data.get("tag_name") != RELEASE or data.get("draft"):
        raise ValueError("wrong_release")
    matches = [a for a in data.get("assets", []) if a.get("name") == ASSET and
               a.get("browser_download_url") == ASSET_URL]
    if len(matches) != 1:
        raise ValueError("release_asset_missing")
    digest = matches[0].get("digest", "")
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
        raise ValueError("publisher_digest_missing")
    return digest[7:]


def download(url, destination, digest, limit):
    h = hashlib.sha256()
    size = 0
    with request(url) as response, destination.open("xb") as stream:
        while chunk := response.read(1024 * 1024):
            size += len(chunk)
            if size > limit:
                raise ValueError("download_size_exceeded")
            h.update(chunk)
            stream.write(chunk)
    if size == 0 or h.hexdigest() != digest:
        raise ValueError("download_checksum_mismatch")


def extract_runtime(archive, destination):
    with tarfile.open(archive, "r:gz") as tar:
        members = tar.getmembers()
        if len(members) > 4096 or sum(m.size for m in members) > MAX_EXTRACTED:
            raise ValueError("archive_limit_exceeded")
        if not hasattr(tarfile, "data_filter"):
            raise RuntimeError("Python security-updated tarfile.data_filter required")
        for member in members:
            tarfile.data_filter(member, str(destination))
            if not (member.isfile() or member.isdir() or member.issym() or member.islnk()):
                raise ValueError("unexpected_archive_type")
        tar.extractall(destination, members=members, filter="data")
    binaries = [p for p in destination.rglob("llama-server") if p.is_file() and not p.is_symlink()]
    if len(binaries) != 1:
        raise ValueError("llama_server_missing_or_ambiguous")
    binaries[0].chmod(0o700)
    return binaries[0].relative_to(destination)


def install(root):
    if platform.system() != "Linux" or platform.machine().lower() not in {"x86_64", "amd64"}:
        raise RuntimeError("this pinned package requires Linux x86_64")
    root = root.expanduser().resolve()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if shutil.disk_usage(root).free < 1600 * MIB:
        raise RuntimeError("need 1600 MiB free disk for safe staging")
    target = root / RELEASE
    if target.exists():
        raise FileExistsError("installation already exists; verify existing files or choose a different directory")
    with tempfile.TemporaryDirectory(prefix=".stage-", dir=root) as temp:
        stage = Path(temp)
        package = stage / "package"
        package.mkdir(mode=0o700)
        archive = stage / ASSET
        model = package / MODEL_NAME
        runtime = package / "runtime"
        runtime.mkdir(mode=0o700)
        print("Downloading and verifying pinned llama.cpp CPU release...", flush=True)
        download(ASSET_URL, archive, runtime_digest(), MAX_ARCHIVE)
        relative_binary = extract_runtime(archive, runtime)
        archive.unlink()
        print("Downloading and verifying Qwen3.5 0.8B Q4_K_M...", flush=True)
        download(MODEL_URL, model, MODEL_SHA, 700 * MIB)
        with model.open("rb") as stream:
            if stream.read(4) != b"GGUF":
                raise ValueError("not_gguf")
        binary = target / "runtime" / relative_binary
        variables = {
            "P1_NEURAL_ENABLE": "1",
            "P1_LLAMA_SERVER": str(binary),
            "P1_GGUF_PATH": str(target / MODEL_NAME),
            "P1_GGUF_SHA256": MODEL_SHA,
        }
        (package / "environment.sh").write_text("".join(
            "export " + k + "=" + shlex.quote(v) + "\n" for k, v in variables.items()))
        (package / "environment.sh").chmod(0o600)
        os.rename(package, target)
    print("Installed and checksummed files; inference has NOT been run.")
    print("Environment settings:", target / "environment.sh")
    print("Apply those settings to the bot's deployment environment, then check P1 readiness.")
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path.home() / ".local/share/prime-p1")
    args = parser.parse_args()
    install(args.directory)
