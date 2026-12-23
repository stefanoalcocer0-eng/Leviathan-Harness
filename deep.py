"""671B only. Read GGUF directories without touching tensor payloads."""
from collections import defaultdict, Counter
import json, math, re, struct, time, hashlib
from functools import lru_cache
from collections import OrderedDict
import engine as e

M=1024**2
def directory(path,with_offset=False):
    with path.open('rb') as f:
        def get(fmt):
            return struct.unpack('<'+fmt,f.read(struct.calcsize('<'+fmt)))[0]
        def string():
            n=get('Q')
            if n>16*M:raise ValueError('Oversized GGUF string')
            return f.read(n).decode('utf8')
        formats={0:'B',1:'b',2:'H',3:'h',4:'I',5:'i',6:'f',7:'?',10:'Q',11:'q',12:'d'}
        def value(kind):
            if kind in formats:return get(formats[kind])
            if kind==8:return string()
            if kind!=9:raise ValueError('Unsupported GGUF metadata')
            k,n=get('I'),get('Q')
            if k in formats:f.seek(n*struct.calcsize('<'+formats[k]),1)
            elif k==8 and n<10000000:
                for _ in range(n):f.seek(get('Q'),1)
            else:raise ValueError('Unexpected GGUF array')
        if f.read(4)!=b'GGUF' or get('I')!=3:raise ValueError('Expected GGUF v3')
        count,keys=get('Q'),get('Q')
        if count>100000 or keys>100000:raise ValueError('Unexpected metadata count')
        meta={}
        for _ in range(keys):
            key=string()
            meta[key]=value(get('I'))
        tensors=[]
        for _ in range(count):
            name=string()
            n=get('I')
            if not 1<=n<=4:raise ValueError('Unexpected rank')
            dims=[get('Q') for _ in range(n)]
            kind=get('I')
            tensors.append((get('Q'),name,dims,kind))
        align=meta.get('general.alignment',32)
        start=(f.tell()+align-1)//align*align
        tensors.sort()
        end=path.stat().st_size-start
        for i,(offset,name,dims,kind) in enumerate(tensors):
            size=(tensors[i+1][0] if i+1<count else end)-offset
            if size<=0:raise ValueError('Invalid tensor span')
            yield (name,dims,kind,size,start+offset) if with_offset else (name,dims,kind,size)

def layout():
    files=[]
    for p in e.paths('deepseek'):
        st=p.stat()
        files.append((p,st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns))
    return _layout(tuple(files))

@lru_cache(maxsize=1)
def _layout(files):
    blocks=Counter()
    experts=defaultdict(list)
    total=0
    seen=set()
    for p,*_ in files:
        for name,dims,kind,size in directory(p):
            if name in seen:raise ValueError('Duplicate tensor '+name)
            seen.add(name)
            total+=math.prod(dims)
            match=re.match(r'blk\.(\d+)\.',name)
            layer=int(match[1]) if match else -1 if name.startswith('token_embd.') else 61
            if '_exps.' in name and len(dims)==3 and dims[-1]==256:
                experts[layer].append((kind,round(size/256)))
            else:blocks[layer]+=size
    if set(experts)!=set(range(3,61)) or not 670e9<total<673e9:
        raise ValueError('Unexpected 671B layout. Check revision and all four shards.')
    groups=Counter(tuple(sorted(v)) for v in experts.values())
    return blocks,groups,total

def plan(h,profile='stream'):
    opts=e.cfg['deepseek']
    ctx=opts['context']
    blocks,groups,total=layout()
    # Approximate upper span includes padding, assumes packed 256-way expert tensors.
    sizes=[(sum(b for _,b in key),n) for key,n in groups.items()]
    routed=sum(b*n*256 for b,n in sizes)
    # Group budgets in b13359 are proportional to host bytes. Each must hold >=8 slots.
    floor=math.ceil(max(9*routed/(256*n) for b,n in sizes)*1.08/M)+64
    if e.cfg.get('custom_671'):
        floor=math.ceil(sum(9*b for b,n in sizes)*1.08/M)+64
    # Reserve scratch and a latent KV estimate. Exact allocations depend on the backend.
    # Wide prompt batches need scratch. Estimated as attention scores plus hidden states.
    wide=min(opts['microbatch'],ctx)
    scratch=math.ceil(wide*(ctx*128*4+7168*4*12)/M) if wide>32 else 0
    overhead=1024+scratch+math.ceil(ctx*61*640*2/M)
    available=0 if e.cfg['cpu_only'] or profile=='cpu' else h['available']
    budget=max(0,available-e.cfg['reserve_vram_mib']-overhead)
    explicit=opts['cache_mib']
    if type(explicit) is not int or explicit<0:raise ValueError('cache_mib must be a nonnegative integer')
    if opts['microbatch'] not in (*range(1,33),64,128,256,512,1024) or not 512<=ctx<=32768:
        raise ValueError('Use microbatch 1–32, 64, 128, 256, 512 or 1024 and context 512–32768 for this profile')
    candidates=[]
    if profile not in ('cpu','reference'):
        from placement import choose
        host_budget=max(0,(h['free']-e.reserve_ram()-1.5)*e.G)
        candidates=choose(blocks,sizes,budget,host_budget,e.cfg.get('custom_671'),explicit)
    cache=0
    gpu=[]
    if candidates:
        cache=candidates[0]['cache_mib']
        gpu=candidates[0]['gpu']
    else:
        # Even when an expert cache cannot fit, offload a shared tail if possible.
        remaining=budget
        for i in range(61,-1,-1):
            cost=math.ceil(blocks[i]*1.05/M)
            if cost>remaining:break
            remaining-=cost
            gpu.append(i)
    cpu=[i for i in range(61) if i not in gpu]
    overrides=[]
    if cache:
        if cpu:overrides.append(r'^blk[.]('+'|'.join(map(str,cpu))+r')[.].*=CPU')
        if 61 not in gpu:overrides.append(r'^output.*=CPU')
    # In the streaming profile, keep device assignments for all layers so the
    # cache can see all routed tensors, including CPU-backed shared blocks.
    layers='all' if cache else len(gpu)
    host=sum(blocks.values())-sum(blocks[i] for i in gpu)
    usable=max(0,(h['free']-e.reserve_ram()-1.5)*e.G-host)
    ram=min(int(usable/M*.45),opts['ram_cache_mib']) if cache and profile!='mapped' else 0
    if ram<64 or not e.cfg.get('custom_671'):ram=0
    estimate=dict(params=total,file_bpw=8*e.catalog['deepseek']['size']/total,
        routed_gib=routed/e.G,other_gib=sum(blocks.values())/e.G,host_shared_gib=host/e.G,
        routed_cold_gb_per_token=routed/32/1e9,cache_floor_mib=floor,cache_mib=cache,
        gpu_shared_blocks=gpu,ram_cache_ceiling_mib=ram,group_count=len(groups),reserve_scratch_mib=overhead,
        warnings=[])
    if host>(h['free']-e.reserve_ram()-1.5)*e.G:estimate['warnings'].append('Shared weights may also fault from SSD every token.')
    if explicit and cache!=explicit:
        estimate['warnings'].append('Requested cache reduced to preserve runtime headroom.')
    if cache<floor:estimate['warnings'].append('Some or all expert layouts may bypass GPU caching.')
    if not cache:estimate['warnings'].append('No GPU expert cache. Expect very slow demand paging.')
    e.message(json.dumps(estimate,indent=2))
    estimate['placements_considered']=len(candidates)
    estimate['top_candidates']=candidates[:6]
    e.safeio.save_json(e.STATE/'placement.json',estimate)
    return dict(name='deepseek',layers=layers,ctx=ctx,threads=e.cfg['threads'] or max(1,h['threads']-1),
                batch=max(32,wide),micro=wide,kv=opts.get('kv','f16'),flash='on' if opts.get('kv','f16')!='f16' else 'auto',cache=cache,temp=.6,
                warnings=estimate['warnings'],host_shared_gib=round(host/e.G,2),
                overrides=overrides,profile=profile,ram_cache=ram,direct=profile!='mapped',trace=opts['trace'])

def configure(s,args,env):
    args+=['--fit','off','--no-warmup','--reasoning-budget',e.cfg['deepseek']['reasoning_tokens']]
    for pattern in s['overrides']:args+=['-ot',pattern]
    env.update(GGML_CUDA_REGISTER_HOST='0',LLAMA_MOE_CACHE_DIRECT_IO=str(int(s['direct'])),
               FORGE_COLD_MAP='1',FORGE_GROUP_FLOOR='1',FORGE_RAM_MIB=str(s['ram_cache']))
    if e.cfg.get('collect_metrics'):args.append('--metrics')
    s['peer']=e.cfg.get('peer')
    if s['peer']=='draft' or e.cfg.get('native_v8'):
        env['LEVIATHAN_ADAPT']='1'
    if s['peer']:
        import peer
        if not 2<=s['micro']<=32:raise ValueError('Peer mode needs microbatch 2–32')
        args.extend(peer.options(s['peer'],env,s))
        if 'peer_total_cache_mib' in s:
            args[args.index('--moe-cache-mib')+1]=s['peer_total_cache_mib']
    if e.cfg.get('native_v8'):
        env['LEVIATHAN_PHASE']='1'
        env['LEVIATHAN_RESERVE_MIB']=str(max(0,int(1024*e.reserve_ram())))
        if not s['direct']:
            env['LEVIATHAN_HINT']='1'
            env['LLAMA_MOE_CACHE_IN_GRAPH']='0'
    env.pop('FORGE_RENEWAL',None)
    s['renewal']=bool(e.cfg.get('custom_671') and e.cfg['deepseek'].get('renewal') and s['cache'])
    if s['renewal']:
        env['FORGE_RENEWAL']='1'
        env['LLAMA_MOE_CACHE_IN_GRAPH']='0'
    env.pop('FORGE_READY_FIRST',None)
    s['ready_first']=bool(e.cfg.get('custom_671') and s['direct'] and s['cache']
                          and e.cfg['deepseek'].get('ready_first'))
    if s['ready_first']:env['FORGE_READY_FIRST']='1'
    draft=0 if s.get('retry') else e.cfg['deepseek'].get('draft_tokens',0)
    if type(draft) is not int or not 0<=draft<=4:
        raise ValueError('draft_tokens must be 0 to 4')
    if draft and draft>=s['micro']:
        raise ValueError('draft_tokens must be smaller than microbatch')
    s['draft_tokens']=draft
    s['draft_kind']='ngram-map-k' if draft else ''
    if draft:
        # ngram-simple returns an empty draft whenever size-m < size-n, which is
        # every width allowed here. map-k has no such limit at b13359.
        args+=['--spec-type','ngram-map-k','--spec-ngram-map-k-size-n',6,
               '--spec-ngram-map-k-size-m',draft]
    env.pop('FORGE_GROUP_PLAN',None)
    s['routing_plan']=False
    if (e.cfg.get('custom_671') and e.cfg['deepseek'].get('routing_plan')
            and s['cache'] and not s['trace']):
        import routing
        try:
            env['FORGE_GROUP_PLAN']=routing.environment(s['cache'])
            s['routing_plan']=True
        except (ValueError,TypeError,KeyError,OSError) as err:
            e.message('Keeping default cache allocation: '+str(err))
    if s['trace'] and s['cache']:
        env['LLAMA_MOE_CACHE_TRACE']=str(e.STATE/f'routing-{time.time_ns()}.mct')

_counts=OrderedDict()

def fit_prompt(messages,desired,sections=None):
    """Count formatted prompts exactly. Only the project excerpt may shrink."""
    ctx=e.active['ctx']
    def size():
        if e.cancel.is_set():raise InterruptedError('Stopped')
        # Keep counts only, scoped to this backend launch. No source text saved.
        key=(e.active.get('session'),hashlib.sha256(json.dumps(messages).encode()).digest())
        if key in _counts:
            _counts.move_to_end(key)
            return _counts[key]
        with e.request('/apply-template',dict(messages=messages),60) as r:
            text=json.load(r)['prompt']
        with e.request('/tokenize',dict(content=text,add_special=True,parse_special=True),60) as r:
            n=len(json.load(r)['tokens'])
        _counts[key]=n
        if len(_counts)>96:_counts.popitem(last=False)
        return n
    tokens=size()
    ceiling=ctx-desired-32
    if tokens>ceiling and sections is not None:
        front,code,tail=sections
        def measure(n):
            messages[-1]['content']=front+code[:n]+tail
            return size()
        lo,hi=0,len(code)
        low,high=measure(0),tokens
        # Bounded interpolation avoids a full binary search over large files.
        # Each accepted length must also pass the real tokenizer.
        # Prefer retaining some source over spending the entire window on output.
        if code and low+96>ceiling:
            minimum=min(desired,max(256,e.cfg['deepseek']['reasoning_tokens']+128))
            ceiling=min(ctx-minimum-32,low+96)
        if high<=ceiling:
            lo,low=hi,high
        elif low<ceiling:
            for _ in range(5):
                if hi-lo<2 or (lo and ceiling-low<8):break
                n=lo+int((hi-lo)*(ceiling-low)/max(1,high-low))
                n=max(lo+1,min(hi-1,n))
                count=measure(n)
                if count<=ceiling:lo,low=n,count
                else:hi,high=n,count
        messages[-1]['content']=front+code[:lo]+tail
        tokens=low
        if code and not lo:
            raise ValueError('No room for project code. Shorten the task or increase deepseek.context.')
    room=ctx-tokens-32
    if room<min(desired,256):raise ValueError('Too little space for an answer. Shorten the task or increase deepseek.context.')
    return tokens,min(room,desired)

def draft_warning(metrics):
    if e.active.get('draft_tokens') and metrics.get('predicted_n',0)>=32 and not metrics.get('draft_n'):
        return 'Drafting was requested but no draft was offered. Do not read this run as a draft comparison.'

def record(metrics):
    # No prompt, source text, file names or model output in the performance log.
    numeric={k:v for k,v in metrics.items() if isinstance(v,(float,int))}
    row=dict(time=time.time(),config=e.active,metrics=numeric,revision=e.catalog['deepseek']['revision'],
             experimental=bool(e.cfg['server_path']),hardware=e.hardware())
    with (e.STATE/'deepseek-runs.jsonl').open('a') as f:f.write(json.dumps(row)+'\n')

def summary():
    import statistics
    groups=defaultdict(list)
    runs=e.STATE/'deepseek-runs.jsonl'
    if not runs.exists():return print('No 671B runs recorded.')
    for line in runs.read_text().splitlines():
        try:r=json.loads(line)
        except ValueError:continue
        c=r['config']
        key=(r['hardware']['gpu'],c['profile'],r['experimental'],c['ctx'],c['micro'],c['cache'],c['ram_cache'],c['trace'],c.get('routing_plan',False),c.get('ready_first',False),c.get('draft_tokens',0),c.get('draft_kind','ngram-simple' if c.get('draft_tokens') else ''),c.get('nvidia',False),c.get('retry',0),c.get('renewal',False))
        groups[key].append(r['metrics'])
    for k,rows in groups.items():
        print('GPU / mode / custom / context / microbatch / GPU cache / RAM allowance / tracing / plan requested / ready first / draft tokens / draft kind / NVIDIA / retry / renewal',k)
        print(len(rows),'completed streams')
        for field in ('cache_n','draft_n','draft_n_accepted','prompt_n','prompt_per_second','predicted_per_second','ttft','elapsed','prompt_tokens','completion_tokens','read_bytes','write_bytes','peak_rss','peak_vram_mib','gpu_util_mean_pct','min_free_vram_mib','sampled_device_used_mib','host_read_mb_s','host_read_mb_per_generated_token','host_write_bytes'):
            values=[x[field] for x in rows if field in x]
            if values:print(' ',field,'median',round(statistics.median(values),3))
