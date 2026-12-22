# -*- coding: utf-8 -*-
import json
d = json.load(open(r'D:\splicing\out\qc_report.json', encoding='utf-8'))
print('meta.machine', d['meta']['machine'])
print('meta.source', d['meta']['source'])
print('meta.script', d['meta']['script'])
print('all_pass', d['all_checks_pass'], d['passed'], d['total_checks'])
for c in d['checks']:
    print(c['id'], c['pass'], '| target:', c['target'])
print('fixed stress checks', d['fixed']['stress_79']['checks'])
print('fixed stress av', d['fixed']['stress_79']['av'])
print('root_db_now', d['fixed'].get('x'), d['checks'][-1]['fixed']['root_db_now'])
print('root files', d['checks'][-1]['fixed']['root_files'])
print('bench', d['bench'])
