"""Boot the upstream guest, run its SMP tests, and capture selected function entries."""
from pathlib import Path
import os, shutil, subprocess, time, re

root = Path(__file__).resolve().parent
elf = root / 'lk/build-qemu-virt-arm64-test/lk.elf'
names = {'mp_sync_exec', 'mp_mbx_generic_irq', 'count_hit'}
nm_tool = shutil.which('llvm-nm')
if not nm_tool and shutil.which('xcrun'):
    nm_tool = subprocess.check_output(['xcrun', '--find', 'llvm-nm'], text=True).strip()
if not nm_tool:
    raise SystemExit('Install LLVM so llvm-nm is available in the analysis environment.')
nm = subprocess.check_output([nm_tool, '-n', elf], text=True)
symbols = {int(pc, 16): name for pc, _, name in re.findall(r'^([a-f0-9]+) (\w) (\S+)$', nm, re.M) if name in names}
assert set(symbols.values()) == names
qemu = os.environ.get('QEMU_SYSTEM_AARCH64') or shutil.which('qemu-system-aarch64')
if not qemu:
    raise SystemExit('Set QEMU_SYSTEM_AARCH64 to the QEMU executable or add it to PATH.')
cmd = [qemu, '-M', 'virt', '-cpu', 'cortex-a76', '-smp', '2', '-m', '512M', '-accel', 'tcg',
       '-nic', 'none', '-display', 'none', '-monitor', 'none', '-serial', 'stdio', '-kernel', elf,
       '-D', root/'blocks.log', '-d', 'exec,nochain', '-dfilter', ','.join(f'0x{pc:x}+1' for pc in symbols)]
log = root / 'console.log'
with log.open('wb') as out:
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=out, stderr=subprocess.STDOUT)
    try:
        for _ in range(150):
            if b'entering main console loop' in log.read_bytes() or proc.poll() is not None:
                break
            time.sleep(.1)
        proc.stdin.write(b'ut mp_tests\r')
        proc.stdin.flush()
        for _ in range(200):
            if re.search(rb'CASE mp_tests +\[PASSED\]', log.read_bytes(), re.I):
                break
            time.sleep(.1)
    finally:
        proc.terminate()
        proc.wait(timeout=10)
rows = []
for line in (root/'blocks.log').read_text().splitlines():
    m = re.search(r'Trace (\d+):.*?\[[^/]+/([a-fA-F0-9]+)/', line)
    if m and int(m[2],16) in symbols:
        rows.append(f'CPU {m[1]}  {symbols[int(m[2],16)]}')
(root/'function-entries.txt').write_text('\n'.join(rows)+'\n')
print(log.read_text(errors='replace')[-2400:])
from collections import Counter
print(Counter(rows))

assert re.search(rb'CASE mp_tests +\[PASSED\]', log.read_bytes()), 'Guest suite did not pass'
for cpu in (0, 1):
    assert f'CPU {cpu}  count_hit' in rows, f'Missing callback on CPU {cpu}'
