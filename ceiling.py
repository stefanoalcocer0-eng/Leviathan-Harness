"""Five-token/s feasibility under extremely optimistic exact-weight cache assumptions."""
import heapq
import json
import math
from pathlib import Path
import replay
import routing
import engine as e

G=1024**3
TARGET=5
LIMIT=2048

def decode(path):
    routing.read_groups(path)
    # Keep only an uninterrupted sequence of 58 consecutive single-token layers.
    best=[]
    run=[]
    step=[]
    for layer,n,ids,size in replay.records(path):
        if n!=1 or len(ids)!=8 or layer!=3+len(step):
            if len(run)>len(best):best=run
            run=[]
            step=[]
            if layer!=3 or n!=1 or len(ids)!=8:continue
        step.append((layer,tuple(ids),size))
        if layer==60:
            run.append(step)
            step=[]
            if len(run)>=LIMIT:return run
    best=max((best,run),key=len)
    if len(best)<32:
        raise ValueError('Need 32 or more contiguous single-token steps with all 58 routed layers. Disable speculative decoding and use a longer reply.')
    return best

def intervals(steps):
    # A saved read requires that byte to stay on chip or in RAM across the
    # entire interval between demands. Allow all first requests a free warm
    # start if they fit, and allow each interval to retain any byte fraction.
    arrivals=[[] for _ in range(1+len(steps)*58)]
    last={}
    total=0
    tick=0
    for step in steps:
        for layer,ids,size in step:
            tick+=1
            for expert in ids:
                key=layer,expert
                arrivals[last.get(key,0)].append((tick,size))
                last[key]=tick
                total+=size
    return arrivals,total

def minimum_reads(arrivals,capacity):
    # Unit-value interval packing for identical bytes. Remove the latest
    # finishing live bytes first when oversubscribed. Group equal end times.
    events=[]
    retained=[0]*len(arrivals)
    live=lost=0
    for tick,new in enumerate(arrivals):
        live-=retained[tick]
        retained[tick]=0
        for end,size in new:
            if not retained[end]:heapq.heappush(events,-end)
            retained[end]+=size
            live+=size
        while live>capacity:
            end=-events[0]
            drop=min(live-capacity,retained[end])
            retained[end]-=drop
            live-=drop
            lost+=drop
            if not retained[end]:heapq.heappop(events)
    return lost

def groups_of_tokens(steps,width):
    # Optimistic speculative verification: every draft accepted, each
    # layer's union loaded at most once, without any scratch-space charge.
    merged=[]
    for start in range(0,len(steps),width):
        batch=steps[start:start+width]
        group=[]
        for index,(layer,ids,size) in enumerate(batch[0]):
            union=set()
            for step in batch:union.update(step[index][1])
            group.append((layer,tuple(union),size))
        merged.append(group)
    return merged

def report(path,bandwidth):
    if not math.isfinite(bandwidth) or bandwidth<=0:raise ValueError('Use positive decimal GB/s')
    steps=decode(path)
    count=len(steps)
    scenarios=[]
    frontier=[]
    for width in (1,2,4,8,16):
        arrivals,total=intervals(groups_of_tokens(steps,width))
        for gib in (2,4,8,12,16,20,28):
            floor=minimum_reads(arrivals,gib*G)/count/1e9
            scenarios.append(dict(verified_width=width,expert_cache_gib=gib,
                union_gb_per_token=total/count/1e9,minimum_read_gb_per_token=floor,
                required_gb_s=floor*TARGET,io_ceiling_tps=bandwidth/floor if floor else None,
                excluded_by_io=floor*TARGET>bandwidth))
        rows=[r for r in scenarios if r['verified_width']==width]
        viable=next((r['expert_cache_gib'] for r in rows if not r['excluded_by_io']),None)
        frontier.append(dict(width=width,first_grid_gib_not_excluded=viable))
    data=dict(frontier=frontier,trace=path.name,single_token_steps=count,assumed_gb_s=bandwidth,target=TARGET,
              model='Ideal offline byte cache. No compute, PCIe, alignment, or shared weight costs.',
              scenarios=scenarios)
    out=path.with_suffix('.ceiling.json')
    out.write_text(json.dumps(data,indent=2))
    print(f'{count} complete routed steps. Assumed SSD bandwidth {bandwidth:g} GB/s.')
    print('Expert-only GiB | minimum GB/token | required GB/s at 5 tok/s | conclusion')
    for r in scenarios:
        if r['verified_width']!=1:continue
        print(f"{r['expert_cache_gib']:15} | {r['minimum_read_gb_per_token']:16.3f} | {r['required_gb_s']:24.3f} |",
              'excluded under assumptions' if r['excluded_by_io'] else 'unproven')
    print('Smallest cache on this grid that passes just the SSD condition, in GiB')
    for row in frontier:
        print('  Tokens verified together',row['width'],'->',row['first_grid_gib_not_excluded'] or 'none')
    print('Optimistic grouped verification scenarios saved in',out)

def main(filename,bandwidth):
    path=Path(filename) if filename!='auto' else max(
        e.STATE.glob('routing-*.mct'),key=lambda p:p.stat().st_mtime,default=None)
    if path is None:raise ValueError('Capture a routing trace first. See FIVE.md.')
    report(path,bandwidth)
