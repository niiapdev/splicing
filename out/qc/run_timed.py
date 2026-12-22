# -*- coding: utf-8 -*-
"""Таймер + пик RAM дерева процессов (psutil) для A/B-бенчмарка.
Использование: python run_timed.py <metrics.json> -- <cmd...>"""
import sys, json, time, subprocess, os
import psutil

def main():
    out_json = sys.argv[1]
    cmd = sys.argv[sys.argv.index('--') + 1:]
    t0 = time.perf_counter()
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         encoding='utf-8', errors='replace')
    peak_tree = 0
    peak_self = 0
    try:
        pp = psutil.Process(p.pid)
        peak_self = pp.memory_info().rss
        while p.poll() is None:
            try:
                procs = [pp] + pp.children(recursive=True)
                tot = 0
                for pr in procs:
                    try:
                        tot += pr.memory_info().rss
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        pass
                peak_tree = max(peak_tree, tot)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
            time.sleep(0.05)
    except psutil.NoSuchProcess:
        pass
    out, _ = p.communicate()
    wall = time.perf_counter() - t0
    elapsed = None
    for line in out.splitlines():
        if line.startswith('ELAPSED '):
            try: elapsed = float(line.split()[1])
            except Exception: pass
    m = {'cmd': cmd, 'returncode': p.returncode, 'wall_sec': round(wall, 3),
         'elapsed_sec': elapsed, 'peak_tree_rss_mb': round(peak_tree / 1048576.0, 1),
         'output_tail': out[-4000:]}
    with open(out_json, 'w', encoding='utf-8') as f:
        json.dump(m, f, ensure_ascii=False, indent=2)
    print(out)
    print(f"WALL {wall:.2f}s ELAPSED {elapsed} PEAK_TREE_RSS {m['peak_tree_rss_mb']} MB RC {p.returncode}")

if __name__ == '__main__':
    main()
