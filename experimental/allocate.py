"""Choose one measured compression candidate per component under an integer byte budget.
Input JSON has budget_mib and groups {component:[{format,bytes,loss}, ...]}.
Loss must come from disjoint calibration data. This never edits a GGUF.
"""
import json, math, sys
from pathlib import Path
def allocate(doc):
    frontier={0:(0,[])}
    for component,variants in doc['groups'].items():
        options={}
        for v in variants:
            cost=math.ceil(v['bytes']/1048576)
            if cost<0 or not math.isfinite(v['loss']):raise ValueError(component)
            for used,(loss,choices) in frontier.items():
                n=used+cost
                if n>doc['budget_mib']:continue
                score=loss+v['loss']
                if n not in options or score<options[n][0]:
                    options[n]=(score,choices+[(component,v['format'])])
        frontier={}
        best=math.inf
        for used in sorted(options):
            if options[used][0]<best:
                frontier[used]=options[used]
                best=options[used][0]
        if not frontier:raise ValueError('No combination fits through '+component)
    used,(loss,choices)=min(frontier.items(),key=lambda item:item[1][0])
    return dict(upper_mib=used,predicted_additive_loss=loss,selection=dict(choices))
if __name__=='__main__':print(json.dumps(allocate(json.loads(Path(sys.argv[1]).read_text())),indent=2))
