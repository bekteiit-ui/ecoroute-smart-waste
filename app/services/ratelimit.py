"""Basit bellek içi hız sınırlayıcı (tek sunucu için yeterli).

Vatandaş QR ihbarlarında ve personel girişinde kötüye kullanımı sınırlar:
- Aynı kişi (IP) kısa sürede çok sayıda sahte "DOLU" ihbarı gönderemez.
- Aynı e-postaya art arda şifre denenemez (kaba kuvvet saldırısı).
"""
from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

_LOCK = threading.Lock()
_HITS: dict[str, deque] = defaultdict(deque)

QR_LIMIT = int(os.getenv("QR_RATE_LIMIT", "6"))             # 10 dakikada en fazla 6 ihbar / kişi
LOGIN_LIMIT = int(os.getenv("LOGIN_RATE_LIMIT", "10"))       # 10 dakikada en fazla 10 giriş denemesi
WINDOW_S = int(os.getenv("RATE_WINDOW_SECONDS", "600"))


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "bilinmiyor"


def hit(key: str, limit: int, window: int = WINDOW_S, message: str = "Çok fazla deneme yapıldı") -> None:
    """Sınır aşıldıysa 429 döndürür; aşılmadıysa denemeyi kaydeder."""
    if limit <= 0:
        return
    now = time.monotonic()
    with _LOCK:
        q = _HITS[key]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            wait_min = max(1, int((window - (now - q[0])) // 60) + 1)
            raise HTTPException(429, f"{message}. Lütfen yaklaşık {wait_min} dakika sonra tekrar deneyin.")
        q.append(now)


def reset(prefix: str = "") -> None:
    with _LOCK:
        for k in [k for k in _HITS if k.startswith(prefix)]:
            del _HITS[k]
