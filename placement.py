"""Compare placements by estimated shared spill and routed coverage, without inference."""
from math import ceil

M=1024**2

def choose(blocks,sizes,budget,host_budget,custom,explicit):
    routed=sum(size*n*256 for size,n in sizes)
    # Approximate 8 active slots + one padding slot and a little alignment.
    need=[ceil(9*size*1.01)+4096 for size,_ in sizes]
    minimum=sum(need)
    limit=int(budget*.62)
    if explicit:
        caches={min(explicit,limit)}
    else:
        # Track abrupt layout-coverage thresholds as well as a coarse grid.
        caches={limit,256,int(budget*.24),ceil(minimum/M)+1}
        caches.update(range(256,limit+1,64))
        for i,(size,n) in enumerate(sizes):
            caches.add(ceil(need[i]*routed/(256*n*size*M))+1)
    costs=[ceil(blocks[i]*1.05/M) for i in range(61,-1,-1)]
    candidates=[]
    total=sum(blocks.values())
    for cache in sorted(caches):
        if not 256<=cache<=limit:continue
        remaining=budget-cache
        gpu=[]
        for i,cost in zip(range(61,-1,-1),costs):
            if cost>remaining:break
            remaining-=cost
            gpu.append(i)
        host=total-sum(blocks[i] for i in gpu)
        spill=max(0,host-host_budget)
        eligible=0
        for i,(size,n) in enumerate(sizes):
            share=cache*M*size*n*256//routed
            if share>=need[i] or (custom and cache*M>=minimum):
                eligible+=size*n*8
        exposed=routed//32-eligible
        # First avoid shared spill and decode payload outside the direct path.
        # Once both fit, favor cache capacity subject to a host safety margin.
        candidates.append(dict(cache_mib=cache,gpu=gpu,shared_gap_mib=ceil(spill/M),
            uncached_routed_mib=ceil(exposed/M),host_shared_mib=ceil(host/M),
            spare_vram_mib=remaining))
    candidates.sort(key=lambda r:(r['shared_gap_mib']+r['uncached_routed_mib'],
                                  r['shared_gap_mib'],-r['cache_mib']))
    return candidates
