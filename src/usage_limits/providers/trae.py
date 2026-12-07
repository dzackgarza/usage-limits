"""Trae usage limits provider.

The ByteCrypto salt arrays originate from the Rust implementation.
Product tier order is Free, Lite, Trial, Pro, Pro+, Ultra (highest index
wins). The quota resets at the start of the next entitlement period.
"""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import UTC, datetime
from typing import NotRequired, TypedDict, cast
from urllib.parse import urlsplit

import requests
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.padding import PKCS7

from usage_limits.base import ProviderAccount
from usage_limits.table import UsageRow

BYTE_CRYPTO_HEADER_LEN = 6
BYTE_CRYPTO_SHA512_LEN = 64
BYTE_CRYPTO_RANDOM_KEY_LEN = 32
BYTE_CRYPTO_PREFIX_AES = bytes([116, 99, 5, 16, 0, 0])

BYTE_CRYPTO_AES_A = bytes(
    [
        82,
        9,
        106,
        213,
        48,
        54,
        165,
        56,
        191,
        64,
        163,
        158,
        129,
        243,
        215,
        251,
        124,
        227,
        57,
        130,
        155,
        47,
        255,
        135,
        52,
        142,
        67,
        68,
        196,
        222,
        233,
        203,
        84,
        123,
        148,
        50,
        166,
        194,
        35,
        61,
        238,
        76,
        149,
        11,
        66,
        250,
        195,
        78,
        8,
        46,
        161,
        102,
        40,
        217,
        36,
        178,
        118,
        91,
        162,
        73,
        109,
        139,
        209,
        37,
    ]
)
BYTE_CRYPTO_AES_B = bytes(
    [
        31,
        221,
        168,
        51,
        136,
        7,
        199,
        49,
        177,
        18,
        16,
        89,
        39,
        128,
        236,
        95,
        96,
        81,
        127,
        169,
        25,
        181,
        74,
        13,
        45,
        229,
        122,
        159,
        147,
        201,
        156,
        239,
        160,
        224,
        59,
        77,
        174,
        42,
        245,
        176,
        200,
        235,
        187,
        60,
        131,
        83,
        153,
        97,
        23,
        43,
        4,
        126,
        186,
        119,
        214,
        38,
        225,
        105,
        20,
        99,
        85,
        33,
        12,
        125,
    ]
)


def byte_crypto_decrypt(encrypted_b64: str) -> str:
    """Decrypt ByteCrypto-encrypted value (AES-128-CBC with SHA-512 integrity).

    Format: base64(header[6] + key_material[32] + ciphertext)
    Key derivation: SHA-512(key_material) + SHA-512(salt_A XOR salt_B) -> SHA-512
    Integrity: decrypted data = SHA512(plaintext)[64] + plaintext
    """
    encrypted_data = base64.b64decode(encrypted_b64)

    if not encrypted_data.startswith(BYTE_CRYPTO_PREFIX_AES):
        raise ValueError("Invalid ByteCrypto header")

    if len(encrypted_data) <= BYTE_CRYPTO_HEADER_LEN + BYTE_CRYPTO_RANDOM_KEY_LEN:
        raise ValueError("ByteCrypto data too short")

    key_material = encrypted_data[
        BYTE_CRYPTO_HEADER_LEN : BYTE_CRYPTO_HEADER_LEN + BYTE_CRYPTO_RANDOM_KEY_LEN
    ]
    ciphertext = encrypted_data[BYTE_CRYPTO_HEADER_LEN + BYTE_CRYPTO_RANDOM_KEY_LEN :]

    if len(ciphertext) == 0 or len(ciphertext) % 16 != 0:
        raise ValueError("Invalid ciphertext length")

    key_hash = hashlib.sha512(key_material).digest()

    salt = bytes(
        a ^ b for a, b in zip(BYTE_CRYPTO_AES_A, BYTE_CRYPTO_AES_B, strict=True)
    )

    merge = key_hash + salt
    merged_hash = hashlib.sha512(merge).digest()

    aes_key = merged_hash[:16]
    iv = merged_hash[16:32]

    cipher = Cipher(algorithms.AES(aes_key), modes.CBC(iv))
    decryptor = cipher.decryptor()
    decrypted_padded = decryptor.update(ciphertext) + decryptor.finalize()

    unpadder = PKCS7(128).unpadder()
    decrypted = unpadder.update(decrypted_padded) + unpadder.finalize()

    if len(decrypted) < BYTE_CRYPTO_SHA512_LEN:
        raise ValueError("Decrypted data too short")

    stored_hash = decrypted[:BYTE_CRYPTO_SHA512_LEN]
    plaintext = decrypted[BYTE_CRYPTO_SHA512_LEN:]

    computed_hash = hashlib.sha512(plaintext).digest()
    if stored_hash != computed_hash:
        raise ValueError("ByteCrypto integrity check failed")

    return plaintext.decode("utf-8")


class TraeQuota(TypedDict):
    basic_usage_limit: float
    bonus_usage_limit: float


class TraeProductExtra(TypedDict):
    subscription_extra: dict[str, object] | None


class TraeEntitlementBaseInfo(TypedDict):
    product_type: int
    quota: TraeQuota
    end_time: int
    product_extra: TraeProductExtra


class TraeUsage(TypedDict):
    basic_usage_amount: float
    bonus_usage_amount: float
    is_flash_consuming: bool
    pay_go_amount: float


class TraeEntitlementPack(TypedDict):
    product_type: int
    status: int
    entitlement_base_info: TraeEntitlementBaseInfo
    usage: TraeUsage
    next_billing_time: int


class TraeUsageResponse(TypedDict):
    code: NotRequired[int]
    is_dollar_usage_billing: NotRequired[bool]
    user_entitlement_pack_list: list[TraeEntitlementPack]


PRODUCT_TIER_ORDER = [0, 8, 9, 1, 4, 6]
PRODUCT_NAMES = {
    0: "Free",
    1: "Pro",
    2: "Package",
    3: "PromoCode",
    4: "Pro+",
    6: "Ultra",
    7: "PayGo",
    8: "Lite",
    9: "Trial",
}

TraeStorage = TypedDict("TraeStorage", {"iCubeAuthInfo://icube.cloudide": str})


class TraeAuth(TypedDict):
    token: str
    host: NotRequired[str]
    loginHost: NotRequired[str]


class TraeProvider(ProviderAccount):
    """Trae usage checker (per-plan quota tracking)."""

    slug = "trae"
    name = "Trae"
    state_dir = "trae_usage"

    def __init__(self) -> None:
        super().__init__()
        from usage_limits.config import resolve_path
        from usage_limits.config import settings as _cfg

        self.state_db = resolve_path(_cfg.paths.trae_storage)

    def provider_name(self) -> str:
        return "Trae"

    def _read_auth(self) -> TraeAuth:
        storage = cast(
            TraeStorage, json.loads(self.state_db.read_text(encoding="utf-8"))
        )
        auth = cast(
            TraeAuth,
            json.loads(byte_crypto_decrypt(storage["iCubeAuthInfo://icube.cloudide"])),
        )
        if not isinstance(auth["token"], str):
            raise TypeError("Trae auth token must be a string")
        return auth

    def get_access_token(self) -> str:
        return self._read_auth()["token"]

    def get_api_origin(self) -> str:
        """Route credentials using the stored account host, never a guessed region."""
        return self._api_origin(self._read_auth())

    def _api_origin(self, auth: TraeAuth) -> str:
        from usage_limits.config import TraeSettings, settings

        if "host" in auth:
            host = auth["host"]
        elif "loginHost" in auth:
            host = auth["loginHost"]
        else:
            raise KeyError("host")
        hostname = urlsplit(host if "://" in host else f"//{host}").hostname
        for region, origin in TraeSettings().region_origins.items():
            if urlsplit(origin).hostname == hostname:
                return settings.trae.region_origins[region]
        raise ValueError(f"Unrecognized Trae account host: {hostname!r}")

    def fetch_raw(self) -> TraeUsageResponse:
        auth = self._read_auth()
        access_token = auth["token"]
        origin = self._api_origin(auth)
        usage_url = f"{origin}/trae/api/v1/pay/ide_user_ent_usage"

        resp = requests.post(
            usage_url,
            headers={
                "Authorization": f"Cloud-IDE-JWT {access_token}",
                "Content-Type": "application/json",
            },
            json={"require_usage": True},
            timeout=30,
        )
        resp.raise_for_status()
        return cast(TraeUsageResponse, resp.json())

    def to_rows(self, raw: TraeUsageResponse) -> list[UsageRow]:
        rows: list[UsageRow] = []

        if "code" in raw:
            if raw["code"] != 0:
                raise ValueError(f"Trae usage API returned code {raw['code']}")
        elif "is_dollar_usage_billing" not in raw:
            raise KeyError("is_dollar_usage_billing")
        elif raw["is_dollar_usage_billing"] is not True:
            raise ValueError("Unsupported Trae usage billing envelope")
        packs = raw["user_entitlement_pack_list"]

        if not packs:
            raise ValueError("Trae usage response contains no entitlement packs")

        def tier_priority(pack: TraeEntitlementPack) -> int:
            pt = pack["entitlement_base_info"]["product_type"]
            if pt in PRODUCT_TIER_ORDER:
                return PRODUCT_TIER_ORDER.index(pt)
            return -1

        best_pack = max(packs, key=tier_priority)

        base_info = best_pack["entitlement_base_info"]

        reset_at = datetime.fromtimestamp(base_info["end_time"] + 1, tz=UTC)

        usage = best_pack["usage"]

        product_extra = base_info["product_extra"]
        subscription_extra = product_extra["subscription_extra"]
        if subscription_extra is not None:
            quota = cast(TraeQuota, subscription_extra["quota"])

            basic_limit = quota["basic_usage_limit"]
            basic_used = usage["basic_usage_amount"]

            if basic_limit > 0:
                pct_used = round((basic_used / basic_limit) * 100)
                rows.append(
                    UsageRow(
                        identifier="Trae (30d)",
                        pct_used=pct_used,
                        reset_at=reset_at,
                    )
                )

            bonus_limit = quota["bonus_usage_limit"]
            bonus_used = usage["bonus_usage_amount"]

            if bonus_limit > 0:
                pct_used = round((bonus_used / bonus_limit) * 100)
                rows.append(
                    UsageRow(
                        identifier="Trae (30d)",
                        pct_used=pct_used,
                        reset_at=reset_at,
                    )
                )

        if not rows:
            raise ValueError("Trae entitlement contains no reportable quota")
        return rows

    def should_anchor(self, rows: list[UsageRow]) -> bool:
        if any(r.is_exhausted for r in rows):
            return False
        return any(r.reset_at is None for r in rows)

    def notify_always(self, rows: list[UsageRow]) -> None:
        if self.should_anchor(rows):
            self.send_ntfy(
                "Trae Window Open",
                "Trae credits available!\n\nFresh session available for work.",
                tags="white_check_mark,rocket",
            )

    def anchor_command(self) -> list[str] | None:
        return None
