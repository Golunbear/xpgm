"""Check the frozen xpgm baseline or reproduce it in an isolated directory."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SNAP = ROOT / 'results'
FLOAT = re.compile(rb'(?<![\w.])[+-]?(?:\d+\.\d+(?:[eE][+-]?\d+)?|\d+[eE][+-]?\d+)(?![\w.])')


def run(*args):
    subprocess.run([sys.executable, '-X', 'utf8', '-B', *args], check=True, cwd=ROOT)


def compare_floats(original, generated, name):
    """Only permit a representation change in a decimal, never a changed label or integer."""
    a, b = FLOAT.finditer(original), FLOAT.finditer(generated)
    ia = ib = 0
    count = 0
    for u, v in zip(a, b):
        if original[ia:u.start()] != generated[ib:v.start()]:
            raise ValueError(f'{name} contains changed text or integer near byte {ia}')
        if u.group() != v.group():
            if not math.isclose(float(u.group()), float(v.group()), abs_tol=1e-12, rel_tol=1e-12):
                raise ValueError(f'{name} changed at byte {u.start()} {u.group()} vs {v.group()}')
            count += 1
        ia, ib = u.end(), v.end()
    if original[ia:] != generated[ib:]:
        raise ValueError(f'{name} has different trailing content')
    return count


def compare(path, strict):
    def load(folder):
        return json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
    ref, new = load(SNAP), load(path)
    if ref['inputs'] != new['inputs'] or ref['outputs'].keys() != new['outputs'].keys():
        raise ValueError('Input manifest or set of outputs changed')
    deltas = {}
    for name in ref['outputs']:
        if new['outputs'][name] == ref['outputs'][name]:
            continue
        if strict:
            raise ValueError(f'Non-identical SHA-256 for {name}')
        deltas[name] = compare_floats((SNAP / name).read_bytes(), (path / name).read_bytes(), name)
    if deltas:
        print('PASS  numeric replay within 1e-12, different decimal tokens per file', deltas)
    else:
        print('PASS  all output hashes identical')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--replay', action='store_true', help='recompute all estimates offline')
    ap.add_argument('--strict', action='store_true', help='require identical replay hashes')
    opts = ap.parse_args()
    if opts.strict and not opts.replay:
        ap.error('--strict requires --replay')
    print('xpgm v1  Python', sys.version.split()[0], flush=True)
    run('-m', 'unittest', 'discover', '-q')
    run('verify.py')
    # Check the original instructions as well as model answers and raw data.
    for line in (ROOT / 'design.sha256').read_text(encoding='utf-8').splitlines():
        digest, name = line.split()
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f'Frozen design input changed: {name}')
    run('signals.py')
    run('signals.py', '--history')
    summary = json.loads((SNAP / 'summary.json').read_text(encoding='utf-8'))
    values = [summary['estimates'][key]['buy_interaction']['mean'] for key in ('llm','reword')]
    if values != [0.25625, -0.125] or summary['robust'] is not False:
        raise ValueError('Unexpected frozen v1 estimates')
    print('PASS  v1 baseline, buy_interaction (pp)', values, 'robust=False', flush=True)
    if opts.replay:
        with tempfile.TemporaryDirectory(prefix='xpgm-') as folder:
            run('study.py', '--out', folder)
            run('verify.py', folder)
            compare(Path(folder), opts.strict)


if __name__ == '__main__':
    main()
