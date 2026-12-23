"""Estimate a contention penalty using comparable service counters, never prompt text."""
import collections,json,math,statistics
from pathlib import Path

def decide(records,pair):
    solo=collections.defaultdict(list)
    shared=collections.defaultdict(list)
    for event in records:
        times=event.get('decode_ms_per_token',{})
        if not event.get('received') or event.get('reused') or len(event['received'])!=len(event['roles']):continue
        if len(event['roles'])==1:dest=solo
        elif set(event['roles'])==set(pair) and event.get('parallel'):dest=shared
        else:continue
        for role,ms in times.items():
            if role in pair and isinstance(ms,(int,float)) and 0<ms<60000:dest[role].append(ms)
    if len(pair)!=2 or any(min(len(solo[r]),len(shared[r]))<4 for r in pair):return True,None
    solo_ms={r:statistics.median(solo[r][-4:]) for r in pair}
    shared_ms={r:statistics.median(shared[r][-4:]) for r in pair}
    # For equal output lengths compare finishing the slowest simultaneous
    # request against the sum of sequential isolated requests.
    ratio=max(shared_ms.values())/sum(solo_ms.values())
    return ratio<=1.15,round(ratio,3)

def recent(path):
    try:
        with path.open('rb') as f:
            f.seek(max(0,path.stat().st_size-262144))
            data=f.read().splitlines()[-256:]
    except OSError:return []
    rows=[]
    for line in data:
        try:rows.append(json.loads(line))
        except ValueError:pass
    return rows

def select(path,pair):
    if len(pair)<2:return True
    rows=recent(path)
    parallel,ratio=decide(rows,pair)
    if parallel:return True
    # Probe occasionally so the scheduler can recover when contention drops.
    matched=[r for r in rows if set(r['roles'])==set(pair)]
    return len(matched[-3:])==3 and all(not r.get('parallel') for r in matched[-3:])

if __name__=='__main__':
    from itertools import combinations
    rows=recent(Path(__file__).resolve().parent/'state/advisor-timing.jsonl')
    for pair in combinations(('coder','scout','review','qwen4'),2):
        parallel,ratio=decide(rows,pair)
        print(*pair,'insufficient data' if ratio is None else ('parallel' if parallel else 'serial'),ratio)
