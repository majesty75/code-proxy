"""Generate the readable SMP projection, compiler view, and direct call sites."""
from pathlib import Path
import json, os, shlex, subprocess
root = Path(__file__).resolve().parent
os.chdir(root / 'lk')
db = json.loads(Path('compile_commands.json').read_text())
entry = next(e for e in db if e['file'] == 'kernel/mp.c')
args = shlex.split(entry['command'])
args = args[:args.index('-c')]
def clang(*options):
    return subprocess.check_output([*args, *options, entry['file']], text=True)
macros = clang('-dM','-E').splitlines()
assert '#define WITH_SMP 1' in macros
(root/'mp.expanded.i').write_text(clang('-E'))
result = subprocess.run(['unifdef','-DWITH_SMP=1',entry['file']], capture_output=True, text=True)
assert result.returncode in (0,1), result.stderr
(root/'mp.product.c').write_text(result.stdout)
ast = json.loads(clang('-fsyntax-only','-Xclang','-ast-dump=json'))
def descend(node):
    yield node
    for child in node.get('inner', []):
        yield from descend(child)
calls = []
for fn in ast['inner']:
    if fn.get('name') not in {'mp_sync_exec','mp_sync_exec_etc','mp_mbx_generic_irq'}: continue
    for node in descend(fn):
        if node.get('kind') != 'CallExpr': continue
        target = list(descend(node['inner'][0]))
        direct = next((x['referencedDecl']['name'] for x in target if x.get('referencedDecl',{}).get('kind')=='FunctionDecl'),None)
        indirect = next((x.get('name') or x.get('referencedDecl',{}).get('name') for x in target if x['kind'] in ('MemberExpr','DeclRefExpr')),None)
        calls.append(f"{fn['name']} -> {direct or ('[indirect] '+str(indirect))}")
(root/'static-calls.txt').write_text('\n'.join(calls)+'\n')
print(len(db), 'compilation commands;',len(calls),'call sites')
