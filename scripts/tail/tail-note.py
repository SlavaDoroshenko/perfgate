"""Advisory rare-long-task note for a perfgate report directory (tail.json).

Applies the count rule of scripts/tail_exceedance.py, unchanged, to the loads of one
comparison: per page, threshold = median(base TBT) + max(100 ms, 20% of that median);
a warning when at least two PR loads are above the threshold and no base load is. The
note never changes the verdict. Evaluation: docs/followup-2026-11-25.md (133 of 150 jobs
with 3 of 20 stalled loads warned; no warning on 200 unchanged jobs without background
load or with the load on separate vCPUs; 5 of 200 under background load on shared vCPUs).

Usage: python tail-note.py REPORT_DIR   (the --out directory of perfgate compare or
compare-refs). Exit code 0 also when there is nothing to report.
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tail_exceedance import ABSOLUTE_MS, MIN_PR_LOADS, RELATIVE, tail_exceedance  # noqa: E402


def runs_file(directory: Path) -> Path | None:
    for candidate in (directory/'runs.jsonl', directory/'comparison'/'runs.jsonl'):
        if candidate.is_file():
            return candidate
    return None


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 3
    runs = runs_file(Path(sys.argv[1]))
    if runs is None:
        print('tail note: no runs.jsonl, skipped', file=sys.stderr)
        return 0
    loads = {}
    for line in runs.read_text().splitlines():
        r = json.loads(line) if line.strip() else None
        if not r or r.get('error') or (r.get('metrics') or {}).get('tbt') is None:
            continue
        loads.setdefault(r['app'], {'base': [], 'pr': []})[r['variant']].append(float(r['metrics']['tbt']))
    pages = {app: (np.array(v['base']), np.array(v['pr'])) for app, v in loads.items()
             if len(v['base']) >= 5 and len(v['base']) == len(v['pr'])}
    out = {'schema': 'perfgate-tail/2',
           'rule': {'test': 'count of loads above median(base TBT) + max(absolute_ms, relative * median)',
                    'absolute_ms': ABSOLUTE_MS, 'relative': RELATIVE,
                    'min_pr_loads': MIN_PR_LOADS, 'max_base_loads': 0},
           'pages': []}
    for app, row in tail_exceedance(pages).items():
        base, pr = pages[app]
        out['pages'].append({'name': app, 'n': len(base),
                             'base_median': row['base_median'], 'pr_median': float(np.median(pr)),
                             'threshold_ms': row['threshold_ms'],
                             'slow_base': row['slow_base'], 'slow_pr': row['slow_pr'],
                             'pr_max': float(pr.max()), 'warning': row['warning']})
    target = runs.parent/'tail.json'
    target.write_text(json.dumps(out, indent=2, allow_nan=False) + '\n')
    warned = [p['name'] for p in out['pages'] if p['warning']]
    print(f'tail note: {", ".join(warned) if warned else "no warning"} ({target})')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
