"""Automatic cross-browser LeetCode cookie extraction for Linux."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
from typing import Iterable, Optional

from cryptography.hazmat.primitives import hashes, padding as sym_padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC


@dataclass
class BrowserCookies:
    browser: str
    profile: str
    session: str
    csrf_token: str


_CHROMIUM_TARGETS: list[tuple[str, str, list[Path]]] = [
    (
        "chrome",
        "Chrome Safe Storage",
        [
            Path.home() / ".config" / "google-chrome",
            Path.home() / ".config" / "google-chrome-beta",
            Path.home() / ".var" / "app" / "com.google.Chrome" / "config" / "google-chrome",
        ],
    ),
    (
        "chromium",
        "Chromium Safe Storage",
        [
            Path.home() / ".config" / "chromium",
            Path.home() / "snap" / "chromium" / "common" / "chromium",
            Path.home() / ".var" / "app" / "org.chromium.Chromium" / "config" / "chromium",
        ],
    ),
    (
        "brave",
        "Brave Safe Storage",
        [
            Path.home() / ".config" / "BraveSoftware" / "Brave-Browser",
            Path.home() / "snap" / "brave" / "current" / ".config" / "BraveSoftware" / "Brave-Browser",
            Path.home() / ".var" / "app" / "com.brave.Browser" / "config" / "BraveSoftware" / "Brave-Browser",
        ],
    ),
    (
        "edge",
        "Microsoft Edge Safe Storage",
        [
            Path.home() / ".config" / "microsoft-edge",
            Path.home() / ".var" / "app" / "com.microsoft.Edge" / "config" / "microsoft-edge",
        ],
    ),
    (
        "vivaldi",
        "Vivaldi Safe Storage",
        [
            Path.home() / ".config" / "vivaldi",
        ],
    ),
]

_FIREFOX_DIRS: list[tuple[str, Path]] = [
    ("firefox", Path.home() / ".mozilla" / "firefox"),
    ("firefox-snap", Path.home() / "snap" / "firefox" / "common" / ".mozilla" / "firefox"),
    ("firefox-flatpak", Path.home() / ".var" / "app" / "org.mozilla.firefox" / ".mozilla" / "firefox"),
    ("librewolf", Path.home() / ".librewolf"),
]


def _copy_sqlite_bundle(db_path: Path, tmp_dir: Path) -> Path:
    """Copy a SQLite DB plus any -wal/-shm sidecars into a temp dir for lock-free reads."""
    dst = tmp_dir / db_path.name
    shutil.copy2(db_path, dst)
    for suffix in ("-wal", "-shm"):
        sidecar = db_path.with_name(db_path.name + suffix)
        if sidecar.exists():
            try:
                shutil.copy2(sidecar, tmp_dir / sidecar.name)
            except OSError:
                pass
    return dst


def _derive_chromium_key(password: bytes) -> bytes:
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA1(),
        length=16,
        salt=b"saltysalt",
        iterations=1,
    )
    return kdf.derive(password)


def _get_secretstorage_password(storage_name: str) -> Optional[bytes]:
    """Query Linux Secret Service (GNOME Keyring / KWallet) for Chromium Safe Storage key."""
    # Prefer SecretStorage directly with a short lookup, fallback to keyring
    try:
        import secretstorage

        bus = secretstorage.dbus_init()
        try:
            collection = secretstorage.get_default_collection(bus)
            if collection.is_locked():
                collection.unlock()
            for item in collection.search_items({"application": storage_name.split()[0].lower()}):
                secret = item.get_secret()
                if secret:
                    return secret
            # Also match by label
            for item in collection.get_all_items():
                if item.get_label() == storage_name:
                    secret = item.get_secret()
                    if secret:
                        return secret
        finally:
            bus.close()
    except Exception:
        pass

    try:
        import keyring

        val = keyring.get_password(storage_name, storage_name.split()[0].lower() + " Safe Storage")
        if not val:
            val = keyring.get_password(storage_name, "Chrome")
        if val:
            return val.encode("utf-8")
    except Exception:
        pass
    return None


def decrypt_chromium_cookie(
    encrypted_value: bytes,
    host_key: str,
    *,
    db_version: int = 0,
    keyring_password: Optional[bytes] = None,
) -> str:
    """Decrypt a Chromium v10/v11 cookie value using AES-128-CBC."""
    if not encrypted_value:
        return ""
    if not (encrypted_value.startswith(b"v10") or encrypted_value.startswith(b"v11")):
        return encrypted_value.decode("utf-8", errors="ignore")

    prefix = encrypted_value[:3]
    ciphertext = encrypted_value[3:]
    if not ciphertext or len(ciphertext) % 16 != 0:
        return ""

    candidate_passwords: list[bytes] = []
    if prefix == b"v11" and keyring_password:
        candidate_passwords.append(keyring_password)
    candidate_passwords.append(b"peanuts")
    if prefix == b"v10" and keyring_password and keyring_password != b"peanuts":
        candidate_passwords.append(keyring_password)

    for pw in candidate_passwords:
        key = _derive_chromium_key(pw)
        cipher = Cipher(algorithms.AES(key), modes.CBC(b" " * 16))
        decryptor = cipher.decryptor()
        padded = decryptor.update(ciphertext) + decryptor.finalize()
        try:
            unpadder = sym_padding.PKCS7(128).unpadder()
            plain = unpadder.update(padded) + unpadder.finalize()
        except ValueError:
            continue

        # Chromium DB v24+ prepends SHA256(host_key) (32 bytes) before the cookie value
        if len(plain) >= 32:
            host_digest = hashlib.sha256(host_key.encode("utf-8")).digest()
            if plain[:32] == host_digest or db_version >= 24:
                plain = plain[32:]

        try:
            text = plain.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if text and all(32 <= ord(ch) < 127 for ch in text):
            return text

    return ""


def _read_chromium_db(
    db_path: Path,
    browser_name: str,
    storage_name: str,
    *,
    keyring_password: Optional[bytes] = None,
) -> Optional[BrowserCookies]:
    if not db_path.exists():
        return None

    with tempfile.TemporaryDirectory() as tmp:
        copied = _copy_sqlite_bundle(db_path, Path(tmp))
        try:
            conn = sqlite3.connect(f"file:{copied}?mode=ro", uri=True)
        except sqlite3.Error:
            return None

        try:
            db_version = 0
            try:
                ver_row = conn.execute("SELECT value FROM meta WHERE key = 'version'").fetchone()
                if ver_row:
                    db_version = int(ver_row[0])
            except sqlite3.Error:
                pass

            rows = conn.execute(
                "SELECT host_key, name, value, encrypted_value FROM cookies "
                "WHERE host_key LIKE '%leetcode.com' AND name IN ('LEETCODE_SESSION', 'csrftoken') "
                "ORDER BY last_access_utc DESC"
            ).fetchall()
        except sqlite3.Error:
            return None
        finally:
            conn.close()

    if not rows:
        return None

    need_v11 = any(enc and enc.startswith(b"v11") for _, _, val, enc in rows if not val)
    pw = keyring_password
    if need_v11 and pw is None:
        pw = _get_secretstorage_password(storage_name)

    found: dict[str, str] = {}
    for host_key, name, value, enc_val in rows:
        if name in found and found[name]:
            continue
        if value:
            found[name] = str(value)
        elif enc_val:
            dec = decrypt_chromium_cookie(
                bytes(enc_val),
                str(host_key),
                db_version=db_version,
                keyring_password=pw,
            )
            if dec:
                found[name] = dec

    if found.get("LEETCODE_SESSION") and found.get("csrftoken"):
        return BrowserCookies(
            browser=browser_name,
            profile=db_path.parent.name,
            session=found["LEETCODE_SESSION"],
            csrf_token=found["csrftoken"],
        )
    return None


def _read_firefox_db(db_path: Path, browser_name: str) -> Optional[BrowserCookies]:
    if not db_path.exists():
        return None
    with tempfile.TemporaryDirectory() as tmp:
        copied = _copy_sqlite_bundle(db_path, Path(tmp))
        try:
            conn = sqlite3.connect(f"file:{copied}?mode=ro", uri=True)
        except sqlite3.Error:
            return None
        try:
            rows = conn.execute(
                "SELECT name, value FROM moz_cookies "
                "WHERE host LIKE '%leetcode.com' AND name IN ('LEETCODE_SESSION', 'csrftoken') "
                "ORDER BY lastAccessed DESC"
            ).fetchall()
        except sqlite3.Error:
            return None
        finally:
            conn.close()

    found = {str(name): str(val) for name, val in rows if val}
    if found.get("LEETCODE_SESSION") and found.get("csrftoken"):
        return BrowserCookies(
            browser=browser_name,
            profile=db_path.parent.name,
            session=found["LEETCODE_SESSION"],
            csrf_token=found["csrftoken"],
        )
    return None


def _iter_chromium_cookie_dbs(base_dir: Path) -> Iterable[Path]:
    if not base_dir.exists():
        return
    for name in ("Default",):
        candidate = base_dir / name / "Cookies"
        if candidate.exists():
            yield candidate
    for child in sorted(base_dir.glob("Profile */Cookies")):
        if child.exists():
            yield child
    # Some older/flat layouts store Cookies directly
    direct = base_dir / "Cookies"
    if direct.exists():
        yield direct


def _try_browser_cookie3(browser_filter: str) -> Optional[BrowserCookies]:
    try:
        import browser_cookie3  # type: ignore
    except ImportError:
        return None

    loaders = {
        "chrome": getattr(browser_cookie3, "chrome", None),
        "chromium": getattr(browser_cookie3, "chromium", None),
        "brave": getattr(browser_cookie3, "brave", None),
        "edge": getattr(browser_cookie3, "edge", None),
        "firefox": getattr(browser_cookie3, "firefox", None),
    }
    targets = loaders.items() if browser_filter == "auto" else [(browser_filter, loaders.get(browser_filter))]
    for name, loader in targets:
        if loader is None:
            continue
        try:
            jar = loader(domain_name="leetcode.com")
            found = {c.name: c.value for c in jar if c.name in ("LEETCODE_SESSION", "csrftoken") and c.value}
            if found.get("LEETCODE_SESSION") and found.get("csrftoken"):
                return BrowserCookies(
                    browser=name,
                    profile="default",
                    session=found["LEETCODE_SESSION"],
                    csrf_token=found["csrftoken"],
                )
        except Exception:
            continue
    return None


def find_leetcode_cookies(browser: str = "auto") -> list[BrowserCookies]:
    """Scan local Linux browsers for active LeetCode session & CSRF cookies."""
    target = browser.strip().lower() or "auto"
    results: list[BrowserCookies] = []
    seen_sessions: set[str] = set()

    # 1. Firefox-family profiles
    if target in ("auto", "firefox", "librewolf"):
        for b_name, base in _FIREFOX_DIRS:
            if target != "auto" and not b_name.startswith(target):
                continue
            if not base.exists():
                continue
            for db_path in sorted(base.glob("*/cookies.sqlite")):
                bc = _read_firefox_db(db_path, b_name)
                if bc and bc.session not in seen_sessions:
                    seen_sessions.add(bc.session)
                    results.append(bc)

    # 2. Chromium-family profiles (Chrome, Brave, Chromium, Edge, Vivaldi)
    for b_name, storage_name, base_dirs in _CHROMIUM_TARGETS:
        if target != "auto" and target != b_name:
            continue
        for base in base_dirs:
            for db_path in _iter_chromium_cookie_dbs(base):
                bc = _read_chromium_db(db_path, b_name, storage_name)
                if bc and bc.session not in seen_sessions:
                    seen_sessions.add(bc.session)
                    results.append(bc)

    # 3. Optional browser_cookie3 fallback
    if not results:
        bc3 = _try_browser_cookie3(target)
        if bc3:
            results.append(bc3)

    return results
