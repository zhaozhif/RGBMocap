import json, sys
sys.stdout.reconfigure(encoding='utf-8')
with open(r'd:\code\python\huludao\白膜\ExMR\RGBMocap_clone\.setup\bootstrap-git\runtime-lock.json') as f:
    lock = json.load(f)
for g in lock['groups']:
    pkgs = g['packages']
    dl = [p for p in pkgs if p.get('url')]
    bn = [p for p in pkgs if p.get('bundled')]
    print(f'{g["key"]:20s} target={g["target"]:25s} download={len(dl)} bundled={len(bn)} py={g["python"]}')
total_dl = sum(len([p for p in g['packages'] if p.get('url')]) for g in lock['groups'])
total_bn = sum(len([p for p in g['packages'] if p.get('bundled')]) for g in lock['groups'])
print(f'Total: {total_dl} download + {total_bn} bundled')
