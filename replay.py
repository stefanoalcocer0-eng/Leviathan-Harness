"""Offline replay for llama.cpp b13359 MCT1 traces. Does not launch inference."""
import json, struct, collections, math
import engine as e

def take(f,fmt):
    spec=struct.Struct('<'+fmt)
    data=f.read(spec.size)
    if len(data)!=spec.size:raise EOFError('Incomplete MCT1 trace. Stop the server and retry.')
    return spec.unpack(data)

def records(path):
    with path.open('rb') as f:
        if f.read(4)!=b'MCT1':raise ValueError('Expected MCT1')
        nlayer,top,groups=take(f,'3I')
        if not (1<=nlayer<=256 and 1<=top<=64 and 1<=groups<=256):raise ValueError('Unexpected trace dimensions')
        weights={}
        for _ in range(groups):
            _,experts,n=take(f,'3I')
            if n>nlayer:raise ValueError('Invalid layer count')
            layers=take(f,f'{n}I')
            take(f,'2d3Q')
            count,=take(f,'I')
            if count>128:raise ValueError('Invalid tensor count')
            size=sum(take(f,f'{count}Q'))
            for layer in layers:weights[layer]=(size,experts)
        while f.peek(1):
            try:
                layer,k,n=take(f,'3i')
                if layer not in weights or not 0<k<=64 or not 0<n<=65536 or n%k:raise ValueError('Invalid record')
                ids=take(f,f'{n}i')
            except EOFError:
                print('Ignoring truncated last record')
                return
            size,total=weights[layer]
            if any(i<0 or i>=total for i in ids):raise ValueError('Invalid expert')
            yield layer,n//k,list(dict.fromkeys(ids)),size

class Pool:
    def __init__(self,mib,second=False):
        self.capacity=mib*1024**2
        self.lines=collections.OrderedDict()
        self.used=0
        self.seen=collections.OrderedDict()
        self.second=second
    def hit(self,key,size):
        if key in self.lines:
            self.lines.move_to_end(key)
            return True
        if self.capacity<size:return False
        if self.second and key not in self.seen:
            self.seen[key]=1
            if len(self.seen)>16384:self.seen.popitem(last=False)
            return False
        while self.used+size>self.capacity:self.used-=self.lines.popitem(last=False)[1]
        self.lines[key]=size
        self.used+=size
        return False

def report(path):
    sizes=[(g,r) for g in (512,1024,2048,3072,4096,6144) for r in (0,512,1536)]
    plans=[(Pool(g),Pool(r,True)) for g,r in sizes]
    stats=[collections.Counter() for _ in plans]
    freq=collections.defaultdict(collections.Counter)
    last={}
    transitions=collections.defaultdict(collections.Counter)
    possible=useful=0
    tokens=collections.Counter()
    raw=0
    for layer,n,ids,size in records(path):
        tokens[layer]+=n
        raw+=len(ids)*size
        if n==1:
            # Forecast only from previous observations of this layer.
            pred=collections.Counter()
            for i in last.get(layer,[]):pred.update(transitions[layer,i])
            predicted={i for i,_ in pred.most_common(2)}
            possible+=len(predicted)*size
            useful+=len(predicted.intersection(ids))*size
            for i in last.get(layer,[]):transitions[layer,i].update(ids)
            last[layer]=ids
        else:last.pop(layer,None)
        freq[layer].update(ids)
        for i in ids:
            for (gpu,ram),s in zip(plans,stats):
                if gpu.hit((layer,i),size):s['gpu']+=size
                elif ram.hit((layer,i),size):s['ram']+=size
                else:s['ssd']+=size
    if not tokens:raise ValueError('No complete cache lookups')
    simulated=[dict(gpu_mib=g,ram_mib=r,payload_gb_per_observed_token=s['ssd']/max(tokens.values())/1e9,
                    gpu_hit_bytes=s['gpu'],ram_hit_bytes=s['ram'],miss_bytes=s['ssd']) for (g,r),s in zip(sizes,stats)]
    result=dict(source=path.name,observed_tokens_by_layer=tokens,bytes_before_cache=raw,
        forecast_precision=useful/possible if possible else None,forecast_waste_upper_bytes=possible-useful,
        hot={k:v.most_common(12) for k,v in freq.items()},simulation=simulated,
        method='Shared LRU + second-touch LRU approximation. Excludes untraced layers, alignment, compute, graph overhead and prompt bypass.')
    out=path.with_suffix('.json')
    out.write_text(json.dumps(result,indent=2))
    print('Wrote',out,'\nForecast precision',result['forecast_precision'])
    for row in simulated:print(row['gpu_mib'],row['ram_mib'],round(row['payload_gb_per_observed_token'],4),'GB/observed token')

