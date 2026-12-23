"""Synthetic contention switch using the actual adaptive policy."""
import json,tempfile,random
from pathlib import Path
from schedule_policy import select
def study():
    rng=random.Random(671)
    pair=['coder','review']
    rows=[]
    with tempfile.TemporaryDirectory() as directory:
        path=Path(directory)/'timing.jsonl'
        for i in range(120):
            factor=(1.15,2.65,1.15)[i//40]
            solo=[rng.uniform(32,40),rng.uniform(43,49)]
            for name,cost in zip(pair,solo):
                with path.open('a') as f:
                    print(json.dumps(dict(roles=[name],received=[name],decode_ms_per_token={name:cost})),file=f)
            parallel=select(path,pair)
            # Equal 64-token replies. All policies receive the same two replies.
            duration=max(solo)*64*factor/1000
            serial=sum(solo)*64/1000
            rows.append((duration,serial,duration if parallel else serial))
            with path.open('a') as f:
                print(json.dumps(dict(roles=pair,received=pair,parallel=parallel,
                         decode_ms_per_token={n:cost*(factor if parallel else 1) for n,cost in zip(pair,solo)})),file=f)
    for start,end in [(0,40),(40,80),(80,120),(0,120)]:
        print(start,end,*(round(sum(x)/(end-start),3) for x in zip(*rows[start:end])))
if __name__=='__main__':study()
