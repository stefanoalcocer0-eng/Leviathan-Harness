"""Opt-in offline allocation of b13359 single-GPU R1 cache groups."""
import collections
import json
import math
from pathlib import Path

import engine as e
from replay import records, take

M = 1024**2
STEP = 8*M

def read_groups(path):
    groups = {}
    with path.open('rb') as f:
        if f.read(4) != b'MCT1':
            raise ValueError('Expected b13359 routing trace')
        layers, used, count = take(f,'3I')
        if layers not in (61,62) or used != 8 or not 1 <= count <= 58:
            raise ValueError('Expected R1 671B trace')
        for _ in range(count):
            dev, experts, n = take(f,'3I')
            if dev or experts != 256 or not 1 <= n <= 58:
                raise ValueError('Single GPU with 256 routed experts required')
            ids = take(f,f'{n}I')
            _,_,host,_,alignment = take(f,'2d3Q')
            nt, = take(f,'I')
            if not 1 <= nt <= 8 or not 1 <= alignment <= M:
                raise ValueError('Invalid cache layout')
            strides = take(f,f'{nt}Q')
            if not all(0 < x < 128*M for x in strides) or host != n*256*sum(strides):
                raise ValueError('Unsupported scales or trace layout')
            groups[ids[0]] = dict(ids=ids, strides=strides, align=alignment, host=host)
    if sorted(i for g in groups.values() for i in g['ids']) != list(range(3,61)):
        raise ValueError('Need complete GPU coverage of routed layers 3 through 60')
    return groups

def allocation(g,slots):
    a=g['align']
    return sum(((s*(slots+1)+a-1)//a)*a for s in g['strides'])

def slots_for(g,capacity):
    lo,hi=0,256*len(g['ids'])
    while lo<hi:
        mid=(lo+hi+1)//2
        if allocation(g,mid)<=capacity:lo=mid
        else:hi=mid-1
    return lo

def baseline(groups,budget):
    total=sum(g['host'] for g in groups.values())
    floors={k:allocation(g,8) for k,g in groups.items()}
    if sum(floors.values())>budget:
        raise ValueError('Insufficient cache for all groups')
    if all(budget*g['host']//total>=floors[k] for k,g in groups.items()):
        floors={k:0 for k in groups}
    extra=budget-sum(floors.values())
    return {k:floors[k]+extra*g['host']//total for k,g in groups.items()}

def histograms(path,groups):
    # LRU stack distances via one Fenwick tree per group. A key has a single
    # live position. No tensor payload or generated text enters this process.
    mapping={layer:k for k,g in groups.items() for layer in g['ids']}
    limit=2048
    hist={k:collections.Counter() for k in groups}
    trees={k:[0]*(limit*len(g['ids'])*8+1) for k,g in groups.items()}
    seen={}
    clock=collections.Counter()
    coverage=collections.Counter()
    def update(tree,pos,delta):
        while pos<len(tree):
            tree[pos]+=delta
            pos+=pos & -pos
    for layer,n,ids,_ in records(path):
        if n!=1 or len(ids)!=8:continue
        if coverage[layer]>=limit:continue
        coverage[layer]+=1
        k=mapping[layer]
        tree=trees[k]
        for expert in ids:
            key=(layer,expert)
            prev=seen.get(key)
            if prev:
                rank=0
                pos=prev
                while pos:
                    rank+=tree[pos]
                    pos-=pos & -pos
                distance=clock[k,'live']-rank+1
                hist[k][distance]+=1
                update(tree,prev,-1)
            else:
                clock[k,'live']+=1
            clock[k]+=1
            seen[key]=clock[k]
            update(tree,clock[k],1)
        if len(coverage)==58 and min(coverage.values())>=limit:break
    if set(coverage)!=set(mapping) or min(coverage.values())<64:
        raise ValueError('Capture at least 64 single-token lookups per routed layer')
    return hist,coverage

def optimize(groups,hist,budget):
    # Multiple choice knapsack, rounded upward in 8 MiB units. Options only
    # appear where the next slot would have saved at least one payload read.
    states={0:(0,{})}
    for k,g in groups.items():
        options={}
        gain=0
        for slots in sorted(set(hist[k])|{8}):
            gain+=hist[k][slots]*sum(g['strides'])
            if slots<8:continue
            cost=math.ceil(allocation(g,slots)/STEP)
            if cost*STEP>budget:break
            options[cost]=gain
        candidates={}
        for used,(score,plan) in states.items():
            for cost,saved in options.items():
                cap=used+cost
                if cap*STEP>budget:break
                if cap not in candidates or candidates[cap][0]<score+saved:
                    candidates[cap]=(score+saved,{**plan,k:cost*STEP})
        states={}
        best=-1
        for cap in sorted(candidates):
            if candidates[cap][0]>best:
                best=candidates[cap][0]
                states[cap]=candidates[cap]
        if not states:raise ValueError('No plan within rounded cache budget')
    plan=max(states.values(),key=lambda x:x[0])[1]
    # Keep any spare space useful for experts unseen in the calibration run.
    residual=budget-sum(plan.values())
    total=sum(g['host'] for g in groups.values())
    return {k:v+residual*groups[k]['host']//total for k,v in plan.items()}

def miss_bytes(groups,hist,coverage,plan):
    total=0
    for k,g in groups.items():
        slots=slots_for(g,plan[k])
        hits=sum(count for distance,count in hist[k].items() if distance<=slots)
        total+=(8*sum(coverage[i] for i in g['ids'])-hits)*sum(g['strides'])
    return total

def calibrate(train,holdout,mib):
    if train.samefile(holdout):raise ValueError('Use two independent traces')
    if not 256<=mib<=16384:raise ValueError('Cache budget outside 256 to 16384 MiB')
    groups=read_groups(train)
    if groups!=read_groups(holdout):raise ValueError('Different cache layouts')
    if len(groups)<2:raise ValueError('Single layout, nothing to rebalance')
    budget=mib*M
    ref=baseline(groups,budget)
    hist,coverage=histograms(train,groups)
    candidate=optimize(groups,hist,budget)
    stats={}
    for label,path in [('train',train),('holdout',holdout)]:
        if label=='holdout':hist,coverage=histograms(path,groups)
        before=miss_bytes(groups,hist,coverage,ref)
        after=miss_bytes(groups,hist,coverage,candidate)
        stats[label]=dict(reference=before,candidate=after,reduction=1-after/max(1,before))
    accepted=all(r['reduction']>=.02 for r in stats.values())
    data=dict(revision=e.catalog['deepseek']['revision'],cache_mib=mib,groups=groups,
              allocations=candidate,estimated_miss_bytes=stats,accepted=accepted)
    dest=e.STATE/'routing-plan.json'
    tmp=dest.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,indent=2))
    tmp.replace(dest)
    print(json.dumps(stats,indent=2))
    print('Estimated LRU payload only. Candidate eligible:',accepted,'File:',dest)

def environment(mib):
    doc=json.loads((e.STATE/'routing-plan.json').read_text())
    if not doc['accepted'] or doc['cache_mib']!=mib or doc['revision']!=e.catalog['deepseek']['revision']:
        raise ValueError('Routing plan rejected or mismatched')
    parts=[]
    for k,g in doc['groups'].items():
        parts.extend([int(k),len(g['ids']),g['host'],doc['allocations'][k]])
    return ' '.join(map(str,parts))

if __name__=='__main__':
    import argparse
    cli=argparse.ArgumentParser()
    cli.add_argument('train',type=Path)
    cli.add_argument('holdout',type=Path)
    cli.add_argument('mib',type=int)
    calibrate(**vars(cli.parse_args()))
