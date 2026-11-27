"""Stage a visual-line-only patch for this exact JgodFly.Core.exe build.

The game's overlay is stored as an XOR-encrypted UTF-8 blob in the native EXE.
This replaces only that fixed-size blob and leaves native code and license edits alone.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
CORE = ROOT / "JgodFly.Core.exe"
PAYLOAD = Path(__file__).with_name("embedded-overlay.min.js")
ORIGINAL_BLOB = Path(__file__).with_name("embedded-overlay-original.bin")
STAGED = ROOT / "JgodFly.Core.visual-line.pending.exe"
MANIFEST = Path(__file__).with_name("embedded-overlay-patch.json")
OFFSET = 0x298840
SIZE = 0x2022E
SEED = 0xDFF676F4
EXPECTED_ORIGINAL_SHA256 = "b52ddf5b52d653b9e72e37ac64f4d7742dd7ce30bc87d31b954b4436031ce8d6"
EXPECTED_ORIGINAL_PLAIN_SHA256 = "d6fb14cb0d26caf88592564009ed838640228b7ad35a79000e1fee07e60cf75a"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def transform(data: bytes) -> bytes:
    state = SEED
    output = bytearray(len(data))
    for index, value in enumerate(data):
        state ^= (state << 13) & 0xFFFFFFFF
        state ^= state >> 17
        state ^= (state << 5) & 0xFFFFFFFF
        state &= 0xFFFFFFFF
        output[index] = value ^ (state & 0xFF)
    return bytes(output)


def main() -> None:
    core = CORE.read_bytes()
    original = core[OFFSET:OFFSET + SIZE]
    if len(original) != SIZE or digest(original) != EXPECTED_ORIGINAL_SHA256:
        raise SystemExit("Core build or embedded overlay differs; refusing to patch")
    if digest(transform(original)) != EXPECTED_ORIGINAL_PLAIN_SHA256:
        raise SystemExit("Embedded overlay decryption check failed")
    if ORIGINAL_BLOB.exists():
        if ORIGINAL_BLOB.read_bytes() != original:
            raise SystemExit("Existing rollback blob differs; refusing to overwrite")
    else:
        ORIGINAL_BLOB.write_bytes(original)

    payload = PAYLOAD.read_bytes()
    if len(payload) > SIZE:
        raise SystemExit("New overlay exceeds the fixed native buffer")
    padded = payload + b" " * (SIZE - len(payload))
    replacement = transform(padded)
    staged = bytearray(core)
    staged[OFFSET:OFFSET + SIZE] = replacement
    if transform(staged[OFFSET:OFFSET + SIZE]) != padded:
        raise SystemExit("Staged payload verification failed")
    STAGED.write_bytes(staged)
    MANIFEST.write_text(json.dumps({
        "coreBeforeSha256": digest(core),
        "corePendingSha256": digest(staged),
        "encryptedBlobOffset": OFFSET,
        "encryptedBlobLength": SIZE,
        "payloadSha256": digest(payload),
        "payloadBytes": len(payload),
        "rollbackBlob": str(ORIGINAL_BLOB.relative_to(ROOT)),
    }, indent=2) + "\n", encoding="utf-8")
    print("STAGED", STAGED)


if __name__ == "__main__":
    main()
