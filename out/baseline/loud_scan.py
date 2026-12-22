import re, subprocess, sys
for path in sys.argv[1:]:
    p = subprocess.run(['ffmpeg','-hide_banner','-nostats','-i',path,'-vn','-filter_complex','ebur128=peak=true','-f','null','-'], capture_output=True, text=True, encoding='utf-8', errors='replace')
    txt = p.stderr
    Ms = [float(m) for m in re.findall(r't:\s*[\d.]+\s+TARGET:-?\d+ LUFS\s+M:\s*(-?[\d.]+)', txt)]
    Ss = [float(m) for m in re.findall(r'M:\s*-?[\d.]+\s+S:\s*(-?[\d.]+)', txt)]
    Ms_valid = [x for x in Ms if x > -100]; Ss_valid = [x for x in Ss if x > -100]
    summ = txt.split('Summary:')[-1] if 'Summary:' in txt else txt[-400:]
    print('FILE', path)
    print('  M min/max', (min(Ms_valid) if Ms_valid else None), (max(Ms_valid) if Ms_valid else None), 'M range', (round(max(Ms_valid)-min(Ms_valid),2) if Ms_valid else None), 'n', len(Ms_valid))
    print('  S min/max', (min(Ss_valid) if Ss_valid else None), (max(Ss_valid) if Ss_valid else None), 'S range', (round(max(Ss_valid)-min(Ss_valid),2) if Ss_valid else None), 'n', len(Ss_valid))
    for line in summ.splitlines():
        if any(k in line for k in ('I:', 'LRA:', 'Peak:', 'Threshold:')): print('   ', line.strip())
