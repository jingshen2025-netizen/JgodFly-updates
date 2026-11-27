from hashlib import sha256
from pathlib import Path
import pefile

root = Path(__file__).resolve().parent.parent
program = root / 'Flyff_爽歪歪飞飞助手_2.0.5.exe'
backup = root / 'Flyff_爽歪歪飞飞助手_2.0.5.before-run-combat-20261120.exe'
staged = root / 'Flyff_爽歪歪飞飞助手_2.0.5.staged.exe'
data = program.read_bytes()
pe = pefile.PE(data=data)
rva = 0x6FD97
offset = pe.get_offset_from_rva(rva)
expected = bytes.fromhex('488d4c2438')
replacement = bytes.fromhex('e945000000')
if data[offset:offset + len(expected)] != expected:
    raise SystemExit('Unexpected run_combat gate bytes; no changes made')
if backup.exists() or staged.exists():
    raise SystemExit('Backup or staged file already exists; no changes made')
backup.write_bytes(data)
patched = bytearray(data)
patched[offset:offset + len(expected)] = replacement
staged.write_bytes(patched)
print('rva', hex(rva), 'offset', hex(offset))
print('backup_sha256', sha256(backup.read_bytes()).hexdigest())
print('staged_sha256', sha256(staged.read_bytes()).hexdigest())
