"""Deterministic exact-identifier recognition for supported chains."""

from __future__ import annotations

import hashlib
import re

_EVM_ADDRESS = re.compile(r"\b0x[a-fA-F0-9]{40}\b")
_BITCOIN_TXID = re.compile(r"(?<![a-fA-F0-9])[a-fA-F0-9]{64}(?![a-fA-F0-9])")
_BASE58_TOKEN = re.compile(
    r"(?<![1-9A-HJ-NP-Za-km-z])[1-9A-HJ-NP-Za-km-z]{26,44}(?![1-9A-HJ-NP-Za-km-z])"
)
_BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_BECH32_TOKEN = re.compile(
    r"(?<![0-9A-Za-z])(?:bc1|tb1|bcrt1)[023456789ac-hj-np-z]{6,71}(?![0-9A-Za-z])",
    re.IGNORECASE,
)
_BECH32_ALPHABET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def extract_exact_identifiers(text: str) -> tuple[tuple[str, str], ...]:
    """Return source-ordered, canonical, unique chain identifiers."""
    located: list[tuple[int, str, str]] = []
    for match in _EVM_ADDRESS.finditer(text):
        located.append((match.start(), "evm_address", match.group(0).lower()))
    for match in _BITCOIN_TXID.finditer(text):
        located.append((match.start(), "bitcoin_txid", match.group(0).lower()))
    for match in _BASE58_TOKEN.finditer(text):
        value = match.group(0)
        decoded = _decode_base58(value)
        if len(decoded) == 32:
            located.append((match.start(), "solana_address", value))
        elif _is_bitcoin_base58check_address(decoded):
            located.append((match.start(), "bitcoin_address", value))
    for match in _BECH32_TOKEN.finditer(text):
        value = match.group(0)
        if _is_bitcoin_segwit_address(value):
            located.append((match.start(), "bitcoin_address", value.lower()))

    hits: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for _, kind, value in sorted(located):
        key = (kind, value)
        if key not in seen:
            seen.add(key)
            hits.append(key)
    return tuple(hits)


def _decode_base58(value: str) -> bytes:
    number = 0
    for character in value:
        number = number * 58 + _BASE58_ALPHABET.index(character)
    payload = number.to_bytes((number.bit_length() + 7) // 8, "big") if number else b""
    return (b"\x00" * (len(value) - len(value.lstrip("1")))) + payload


def _is_bitcoin_base58check_address(decoded: bytes) -> bool:
    if len(decoded) != 25 or decoded[0] not in {0x00, 0x05, 0x6F, 0xC4}:
        return False
    checksum = hashlib.sha256(hashlib.sha256(decoded[:-4]).digest()).digest()[:4]
    return decoded[-4:] == checksum


def _is_bitcoin_segwit_address(value: str) -> bool:
    if value.lower() != value and value.upper() != value:
        return False
    normalized = value.lower()
    separator = normalized.rfind("1")
    hrp = normalized[:separator]
    if hrp not in {"bc", "tb", "bcrt"} or len(normalized) > 90:
        return False
    try:
        data = [_BECH32_ALPHABET.index(character) for character in normalized[separator + 1 :]]
    except ValueError:
        return False
    if len(data) < 7:
        return False
    checksum = _bech32_polymod(_bech32_hrp_expand(hrp) + data)
    witness_version = data[0]
    program = _convert_5bit_groups(data[1:-6])
    if witness_version > 16 or program is None or not 2 <= len(program) <= 40:
        return False
    if witness_version == 0:
        return len(program) in {20, 32} and checksum == 1
    return checksum == 0x2BC830A3


def _bech32_hrp_expand(hrp: str) -> list[int]:
    return (
        [ord(character) >> 5 for character in hrp]
        + [0]
        + [ord(character) & 31 for character in hrp]
    )


def _bech32_polymod(values: list[int]) -> int:
    generators = (0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)
    checksum = 1
    for value in values:
        high = checksum >> 25
        checksum = ((checksum & 0x1FFFFFF) << 5) ^ value
        for index, generator in enumerate(generators):
            if (high >> index) & 1:
                checksum ^= generator
    return checksum


def _convert_5bit_groups(values: list[int]) -> bytes | None:
    accumulator = 0
    bits = 0
    output = bytearray()
    for value in values:
        accumulator = (accumulator << 5) | value
        bits += 5
        while bits >= 8:
            bits -= 8
            output.append((accumulator >> bits) & 0xFF)
    if bits >= 5 or ((accumulator << (8 - bits)) & 0xFF):
        return None
    return bytes(output)


__all__ = ["extract_exact_identifiers"]
