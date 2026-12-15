"""Opt-in, CPU-only local inference. No provider keys, Discord APIs or action tools.

A fresh llama-server child handles one request on loopback, then exits. The
deployment owner supplies a trusted binary and a pinned, local GGUF file.
"""
from __future__ import annotations
import asyncio
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import secrets
import socket
import time

import aiohttp

log = logging.getLogger(__name__)
MIB = 1024 * 1024
HOST_BUDGET = 2048 * MIB
START_HEADROOM = 1152 * MIB
STOP_HEADROOM = 320 * MIB
MAX_MODEL_BYTES = 700 * MIB
MAX_PROMPT_CHARS = 500
MAX_RESPONSE_BYTES = 64 * 1024
TIMEOUT = 40
_GATE = asyncio.Lock()
_waiting = 0
_active_since = None
_runtime_counts = {"success": 0, "failure": 0, "busy": 0, "memory": 0, "timeout": 0}
_last_failure = None
_last_ms = 0
_retry_after = 0.0
_verified = None
_warm = None
_WARM_IDLE = 12
_WARM_HEADROOM = 512 * MIB


def _memory():
    """Conservative cgroup v2/v1 remaining memory; fail closed if unavailable."""
    try:
        groups = Path("/proc/self/cgroup").read_text().splitlines()
        candidates = []
        for line in groups:
            _, controllers, relative = line.split(":", 2)
            if controllers == "":
                root, limit_name, use_name = Path("/sys/fs/cgroup"), "memory.max", "memory.current"
            elif "memory" in controllers.split(","):
                root, limit_name, use_name = Path("/sys/fs/cgroup/memory"), "memory.limit_in_bytes", "memory.usage_in_bytes"
            else:
                continue
            current = root / relative.lstrip("/")
            if not (current / use_name).is_file():
                current = root
            while current == root or root in current.parents:
                try:
                    limit_text = (current / limit_name).read_text().strip()
                    used = int((current / use_name).read_text().strip())
                    if limit_text != "max":
                        limit = int(limit_text)
                        if 0 < limit < (1 << 60) and used >= 0:
                            candidates.append((min(limit, HOST_BUDGET), used))
                except (OSError, ValueError):
                    pass
                if current == root:
                    break
                current = current.parent
        return min(candidates, key=lambda item: item[0] - item[1]) if candidates else None
    except (OSError, ValueError):
        return None


def _headroom():
    memory = _memory()
    return max(0, memory[0] - memory[1]) if memory else None


def configure_installed_runtime(home=None):
    """Discover the operator's standard pinned installation on process startup.

    Explicit environment configuration always wins, including an explicit
    disable or partial configuration. Never source executable shell text,
    download files, hash hundreds of MiB, or start inference during boot.
    """
    names = ("P1_NEURAL_ENABLE", "P1_LLAMA_SERVER", "P1_GGUF_PATH", "P1_GGUF_SHA256")
    if any(name in os.environ for name in names):
        return "explicit"
    from prime_p1_install import RELEASE, MODEL_NAME, MODEL_SHA
    try:
        root = (Path(home) if home is not None else Path.home()) / ".local/share/prime-p1" / RELEASE
        binary = root / "runtime" / ("llama-" + RELEASE) / "llama-server"
        model = root / MODEL_NAME
        if not binary.is_file() or not os.access(binary, os.X_OK) or not model.is_file():
            return "missing"
        if not (0 < model.stat().st_size <= MAX_MODEL_BYTES):
            return "invalid"
        with model.open("rb") as stream:
            if stream.read(4) != b"GGUF":
                return "invalid"
        # Only an explicitly installed, complete default package is discovered.
        if not (root / "environment.sh").is_file():
            return "missing"
        os.environ.update({
            "P1_NEURAL_ENABLE": "1",
            "P1_LLAMA_SERVER": str(binary.absolute()),
            "P1_GGUF_PATH": str(model.absolute()),
            "P1_GGUF_SHA256": MODEL_SHA,
        })
        return "configured"
    except (OSError, RuntimeError, ValueError):
        return "unavailable"


def _paths():
    if os.getenv("P1_NEURAL_ENABLE", "").strip() != "1":
        return None
    binary = Path(os.getenv("P1_LLAMA_SERVER", ""))
    model = Path(os.getenv("P1_GGUF_PATH", ""))
    digest = os.getenv("P1_GGUF_SHA256", "").strip().lower()
    if (not binary.is_absolute() or not model.is_absolute()
            or not re.fullmatch(r"[0-9a-f]{64}", digest)):
        return None
    try:
        if not binary.is_file() or not os.access(binary, os.X_OK) or not model.is_file():
            return None
        stat = model.stat()
        if not 0 < stat.st_size <= MAX_MODEL_BYTES:
            return None
        with model.open("rb") as stream:
            if stream.read(4) != b"GGUF":
                return None
        return binary, model, digest, (stat.st_ino, stat.st_size, stat.st_mtime_ns)
    except OSError:
        return None


def _verify(paths):
    global _verified
    _, model, expected, stamp = paths
    key = (str(model), expected, stamp)
    if _verified == key:
        return True
    with model.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != expected:
        return False
    _verified = key
    return True


def _warm_available(paths=None):
    return bool(_warm and _warm[0].returncode is None and (paths is None or _warm[4] == paths))


def _can_start(paths):
    free = _headroom()
    return free is not None and free >= (_WARM_HEADROOM if _warm_available(paths) else START_HEADROOM)


def status():
    memory = _memory()
    paths = _paths()
    free = _headroom()
    warm = bool(paths and _warm_available(paths))
    required = _WARM_HEADROOM if warm else START_HEADROOM
    return {
        "host_enabled": os.getenv("P1_NEURAL_ENABLE", "").strip() == "1",
        "files_present": paths is not None,
        "memory_known": memory is not None,
        "headroom_mib": free // MIB if free is not None else None,
        "required_mib": required // MIB,
        "busy": _GATE.locked(),
        "waiting": _waiting,
        "active_seconds": round(time.monotonic() - _active_since, 1) if _active_since is not None else 0,
        "runtime_counts": dict(_runtime_counts),
        "last_failure": _last_failure,
        "last_ms": _last_ms,
        "warm": warm,
        "cooldown": time.monotonic() < _retry_after,
        "model": "Qwen 0.8B GGUF (operator supplied)",
        "ready": bool(paths and free is not None and free >= required
                      and not _GATE.locked() and time.monotonic() >= _retry_after),
    }


def _port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


async def _stop(process):
    if process.returncode is None:
        try:
            process.terminate()
        except ProcessLookupError:
            pass
        try:
            await asyncio.wait_for(process.wait(), 2)
        except asyncio.TimeoutError:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()


async def _watch(process):
    while process.returncode is None:
        free = _headroom()
        if free is None or free < STOP_HEADROOM:
            await _stop(process)
            return
        await asyncio.sleep(0.2)


def clean_answer(payload):
    try:
        message = payload["choices"][0]["message"]
        if message.get("tool_calls") or message.get("function_call"):
            return None
        text = message["content"]
    except (KeyError, IndexError, TypeError, AttributeError):
        return None
    if not isinstance(text, str):
        return None
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    if "<think>" in text or "<tool_call" in text or not text:
        return None
    return text[:1200]


async def _json_request(session, method, url, **kwargs):
    async with session.request(method, url, allow_redirects=False, **kwargs) as response:
        if response.status != 200:
            return None
        raw = await response.content.read(MAX_RESPONSE_BYTES + 1)
        # A single read is not guaranteed to reach EOF; collect bounded chunks.
        while not response.content.at_eof() and len(raw) <= MAX_RESPONSE_BYTES:
            raw += await response.content.read(min(4096, MAX_RESPONSE_BYTES + 1 - len(raw)))
        if len(raw) > MAX_RESPONSE_BYTES:
            return None
        return json.loads(raw)


async def _discard_warm():
    global _warm
    current, _warm = _warm, None
    if current:
        process, watcher, _, _, _, idle = current
        if idle is not None and idle is not asyncio.current_task():
            idle.cancel()
        watcher.cancel()
        await asyncio.gather(watcher, return_exceptions=True)
        await _stop(process)


async def _idle_close(process):
    await asyncio.sleep(_WARM_IDLE)
    async with _GATE:
        if _warm and _warm[0] is process:
            await _discard_warm()


async def close_runtime():
    async with _GATE:
        await _discard_warm()


async def _infer(paths, prompt, *, routing=False, warm=False, system_extra="", history=(), available=None):
    global _warm
    binary, model, _, _ = paths
    if warm and _warm_available(paths) and _can_start(paths):
        process, watcher, port, key, _, idle = _warm
        _warm = None
        if idle:
            idle.cancel()
    else:
        await _discard_warm()
        if not _can_start(paths):
            return None
        port, key = _port(), secrets.token_urlsafe(32)
        # Do not inherit provider tokens, Discord tokens or other service credentials.
        env = {name: os.environ[name] for name in ("PATH", "LD_LIBRARY_PATH", "LANG", "LC_ALL", "TZ") if name in os.environ}
        env["LLAMA_API_KEY"] = key
        args = [str(binary), "-m", str(model), "--host", "127.0.0.1", "--port", str(port),
                "-c", "1024", "-np", "1", "-t", "1", "-tb", "1", "-b", "64", "-ub", "64",
                "-ngl", "0", "--no-webui", "--reasoning", "off", "--no-context-shift"]
        process = await asyncio.create_subprocess_exec(*args, env=env, stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        watcher = asyncio.create_task(_watch(process))
    keep = False
    try:
        base = f"http://127.0.0.1:{port}"
        async with aiohttp.ClientSession(trust_env=False, headers={"Authorization": "Bearer " + key},
                                         timeout=aiohttp.ClientTimeout(total=TIMEOUT)) as session:
            deadline = time.monotonic() + 15
            while process.returncode is None and time.monotonic() < deadline:
                try:
                    result = await _json_request(session, "GET", base + "/v1/models")
                    if isinstance(result, dict) and result.get("data"):
                        break
                except (aiohttp.ClientError, OSError, ValueError):
                    pass
                await asyncio.sleep(0.25)
            else:
                return None
            if process.returncode is not None:
                return None
            model_id = result["data"][0]["id"]
            # No tools, no member records, no stored conversation, no source text.
            system = "أنت مساعد P1. أجب بالعربية باختصار واحترام. لا تعاتب السائل أو تدّعي أنه كرر كلامه. لا تستطيع تنفيذ إجراءات أو قراءة بيانات السيرفر. لا تدّع أنك نفذت أمراً. إذا طلب المستخدم إجراءً أو بيانات خاصة فاطلب توضيحاً أو وجهه للأوامر المحلية. لا تخترع معلومات عن السيرفر. هذا رد لغوي فقط."
            if routing:
                from prime_p1_semantic import system_for
                system = system_for(available)
            if system_extra:
                system += "\n" + system_extra[:180]
            messages = [{"role": "system", "content": system}]
            if not routing:
                for user, reply in history[-1:]:
                    messages.extend(({"role": "user", "content": user[:180]},
                                     {"role": "assistant", "content": reply[:240]}))
            messages.append({"role": "user", "content": prompt})
            result = await _json_request(session, "POST", base + "/v1/chat/completions", json={
                "model": model_id,
                "messages": messages,
                "cache_prompt": False,
                "temperature": 0.0 if routing else 0.2, "max_tokens": 160, "stream": False,
                **({"response_format": {"type": "json_object"}} if routing else {}),
                "chat_template_kwargs": {"enable_thinking": False},
            })
            output = clean_answer(result)
            free = _headroom()
            keep = bool(output and warm and process.returncode is None and free is not None and free >= _WARM_HEADROOM)
            return output
    finally:
        if keep:
            _warm = (process, watcher, port, key, paths, asyncio.create_task(_idle_close(process)))
        else:
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)
            await _stop(process)


async def answer(prompt, config, *, routing=False, history=()):
    """One inference at a time; optional bounded wait for two requests."""
    global _waiting, _active_since, _last_ms, _last_failure, _retry_after
    natural = config.get("natural_commands", {})
    if not natural.get("local_neural", False) or not isinstance(prompt, str) or not 1 <= len(prompt) <= MAX_PROMPT_CHARS:
        return None
    if time.monotonic() < _retry_after:
        return None
    if _GATE.locked() or _waiting:
        if not natural.get("local_queue", False) or _waiting >= 2:
            _runtime_counts["busy"] += 1
            return None
        _waiting += 1
        try:
            await asyncio.wait_for(_GATE.acquire(), 8)
        except asyncio.TimeoutError:
            _runtime_counts["busy"] += 1
            return None
        finally:
            _waiting -= 1
    else:
        await _GATE.acquire()
    _active_since = time.monotonic()
    try:
        if time.monotonic() < _retry_after:
            return None
        paths = _paths()
        # Release an idle child before evaluating cold-start memory. A caller
        # that disables warm mode (or changes model files) cannot reuse it.
        if _warm and (not natural.get("local_warm", False) or not paths or not _warm_available(paths)):
            await _discard_warm()
        if paths is None or not _can_start(paths):
            await _discard_warm()
            _runtime_counts["memory"] += 1
            _last_failure = "files_or_memory"
            return None
        try:
            if not await asyncio.to_thread(_verify, paths):
                _last_failure = "checksum"
                _runtime_counts["failure"] += 1
                await _discard_warm()
                return None
            if not _can_start(paths):
                await _discard_warm()
                return None
            tone = {"saudi":"Use natural casual Saudi Arabic.", "hadrami":"Use concise Yemeni Hadrami Arabic.",
                    "witty":"Use gentle witty Arabic without insults.", "director":"Use concise professional managerial Arabic.",
                    "friendly": "Use warm casual Arabic.", "formal": "Use formal concise Arabic.", "gaming": "Use playful concise Arabic."}.get(natural.get("local_tone"), "")
            name = str(natural.get("local_name", "P1"))
            extra = ("Assistant name: " + name + ". " + tone) if re.fullmatch(r"[\w \u0600-\u06ff-]{1,24}", name) else tone
            options = {}
            if routing:
                options["routing"] = True
                if config.get("_p1_available") is not None:
                    options["available"] = config["_p1_available"]
            if natural.get("local_warm", False):
                options["warm"] = True
            if extra and (natural.get("local_name") or natural.get("local_tone")):
                options["system_extra"] = extra
            if history and not routing:
                options["history"] = history
            request = _infer(paths, prompt, **options)
            result = await asyncio.wait_for(request, TIMEOUT)
            if not result:
                _retry_after = time.monotonic() + 60
                _runtime_counts["failure"] += 1
                _last_failure = "empty_response"
                await _discard_warm()
            else:
                _runtime_counts["success"] += 1
                _last_failure = None
            return result
        except (OSError, ValueError, KeyError, IndexError, TypeError, asyncio.TimeoutError, aiohttp.ClientError) as error:
            _retry_after = time.monotonic() + 60
            _runtime_counts["failure"] += 1
            if isinstance(error, asyncio.TimeoutError):
                _runtime_counts["timeout"] += 1
                _last_failure = "timeout"
            else:
                _last_failure = "runtime_error"
            await _discard_warm()
            log.warning("P1 local inference unavailable; no action executed")
            return None

    finally:
        _last_ms = round((time.monotonic() - _active_since) * 1000)
        _active_since = None
        _GATE.release()
