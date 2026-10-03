from __future__ import annotations

import html
import json
import re
import time
import urllib.error
import urllib.request
from typing import Any

def _json_request(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: int,
    timestamp: bool = False,
) -> dict[str, Any]:
    if timestamp:
        separator = "&" if "?" in url else "?"
        url = f"{url}{separator}timestamp={int(time.time() * 1000)}"
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers=headers or {}, method=method.upper())
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError:
            raise
        except urllib.error.URLError as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(1 + attempt)
                continue
            raise
    raise RuntimeError(last_error)


def _safe_json_request(*args: Any, **kwargs: Any) -> dict[str, Any]:
    try:
        return _json_request(*args, **kwargs)
    except urllib.error.HTTPError as exc:
        return {"error": f"HTTP {exc.code}: {exc.reason}"}
    except urllib.error.URLError as exc:
        return {"error": f"URL error: {exc.reason}"}
    except Exception as exc:  # noqa: BLE001 - probe result.
        return {"error": f"{type(exc).__name__}: {exc}"}


def _json_headers(referer: str, *, origin: str | None = None) -> dict[str, str]:
    headers = {
        "accept": "application/json, text/plain, */*",
        "content-type": "application/json;charset=UTF-8",
        "referer": referer,
        "user-agent": "Mozilla/5.0",
    }
    if origin:
        headers["origin"] = origin
    return headers


def _moka_init(url: str, *, timeout: int) -> dict[str, Any]:
    request = urllib.request.Request(url, headers={"user-agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            text = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        if "dji/143359" in url and "redirect" in str(exc).lower():
            return _dji_moka_fallback_init(url)
        raise
    match = re.search(r'id="init-data"[^>]*value="([\s\S]*?)"', text)
    if not match:
        if "dji/143359" in url:
            return _dji_moka_fallback_init(url)
        raise ValueError("Moka init-data not found")
    data = json.loads(html.unescape(match.group(1)))
    return {"base_url": "https://app.mokahr.com", "init_url": url, "data": data, "aes_iv": data["aesIv"]}


def _dji_moka_fallback_init(url: str) -> dict[str, Any]:
    return {
        "base_url": "https://app.mokahr.com",
        "init_url": url,
        "data": {
            "org": {"id": "dji"},
            "siteId": "143359",
            "mode": "campus",
            "aesIv": "de7c21ed8d6f50fe",
        },
        "aes_iv": "de7c21ed8d6f50fe",
    }


def _moka_post(path: str, payload: dict[str, Any], init: dict[str, Any], *, timeout: int) -> dict[str, Any]:
    response = _json_request(
        init["base_url"] + path,
        method="POST",
        payload=payload,
        headers=_json_headers(init["init_url"], origin=init["base_url"]),
        timeout=timeout,
    )
    if "necromancer" not in response:
        return response
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from cryptography.hazmat.primitives.padding import PKCS7

    key = str(response["necromancer"]).encode("utf-8")
    iv = str(init["aes_iv"]).encode("utf-8")
    encrypted = response["data"]
    import base64

    cipher = Cipher(algorithms.AES(key), modes.CBC(iv))
    decryptor = cipher.decryptor()
    padded = decryptor.update(base64.b64decode(encrypted)) + decryptor.finalize()
    unpadder = PKCS7(128).unpadder()
    plaintext = unpadder.update(padded) + unpadder.finalize()
    return json.loads(plaintext.decode("utf-8"))
