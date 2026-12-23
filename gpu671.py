"""Read-only NVIDIA discovery plus per-server memory policy for Forge."""
import csv
import json
import os
import re
import subprocess
import time

FIELDS='uuid,name,driver_version,memory.total,memory.free,utilization.gpu'

def cards():
    data=subprocess.check_output(
        ['nvidia-smi','--query-gpu='+FIELDS,'--format=csv,noheader,nounits'],
        text=True,timeout=5,stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    rows=[]
    for row in csv.reader(data.splitlines(),skipinitialspace=True):
        if len(row)!=6:continue
        uid,name,driver,total,free,load=(v.strip() for v in row)
        if not re.fullmatch('GPU-[a-fA-F0-9-]+',uid) or not total.isdecimal() or not free.isdecimal():continue
        rows.append(dict(uuid=uid,name=name,driver=driver,total=int(total),free=int(free),
                         utilization=int(load) if load.isdecimal() else None))
    return rows

def select():
    try:
        devices=cards()
    except (OSError,subprocess.SubprocessError) as err:
        raise RuntimeError('NVIDIA driver query failed. Check nvidia-smi or use Launch-671B for CPU mode.') from err
    visible=os.environ.get('CUDA_VISIBLE_DEVICES')
    if visible is not None:
        allowed=visible.split(',')
        # Numeric CUDA ordinals do not necessarily match nvidia-smi indexes.
        if len(devices)==1 and visible=='0':pass
        elif all(x.startswith('GPU-') for x in allowed):
            devices=[d for d in devices if d['uuid'] in allowed]
        else:
            raise RuntimeError('Use a full GPU UUID in CUDA_VISIBLE_DEVICES for this launcher.')
    if not devices:raise RuntimeError('No visible NVIDIA device with usable memory counters.')
    return max(devices,key=lambda d:(d['free'],d['total']))

def sample(uid):
    samples=[]
    for i in range(3):
        if i:time.sleep(.35)
        row=next((d for d in cards() if d['uuid']==uid),None)
        if not row:raise RuntimeError('Selected NVIDIA GPU is no longer available.')
        samples.append(row['free'])
    return samples

def configure(engine):
    if engine.cfg['cpu_only']:raise ValueError('cpu_only is enabled. Use the standard launcher.')
    gpu=select()
    engine.nvidia_uuid=gpu['uuid']
    engine.message(f"Selected {gpu['name']} · driver {gpu['driver']} · {gpu['free']} MiB free")
    if not engine.ready('deepseek'):
        raise RuntimeError('Run Download-671B before launching the NVIDIA profile.')

def recent_oom(log,offset):
    if not log.exists():return False
    with log.open('rb') as f:
        f.seek(max(offset,log.stat().st_size-131072))
        text=f.read().decode(errors='replace').lower()
    return bool(re.search(r'(?:cuda|cublas)[^\n]{0,140}(?:out of memory|error_out_of_memory|failed to allocate|alloc_failed)|failed to allocate[^\n]{0,150}cuda',text))

def launch(engine,deep,profile,mode):
    uid=engine.nvidia_uuid
    log=engine.STATE/'engine.log'
    audit=engine.STATE/'nvidia-loads.jsonl'
    penalty=0
    initial=None
    for attempt in range(2):
        if engine.cancel.is_set():raise InterruptedError('Stopped')
        engine.message('Sampling NVIDIA memory headroom')
        samples=sample(uid)
        hw=engine.hardware()
        initial=min(samples) if initial is None else min(initial,min(samples))
        hw['available']=max(0,initial-penalty)
        s=deep.plan(hw,profile)
        if not s['layers']:
            raise MemoryError('Insufficient free GPU memory for NVIDIA profile. Close GPU apps or use standard CPU mode.')
        if attempt:
            # Step a wide prompt batch down before giving up on it.
            wide=s['micro']>32
            s.update(micro=s['micro']//4 if wide else min(s['micro'],2),batch=max(32,s['micro']//4) if wide else 16)
            s['warnings'].append('CUDA allocation retry with more reserved VRAM and smaller batches.')
        s.update(mode=mode,auto=False,nvidia=True,retry=attempt)
        offset=log.stat().st_size if log.exists() else 0
        row=dict(start=time.time(),gpu=hw['gpu'],free_mib=samples,additional_reserve_mib=penalty,
                 profile=profile,cache_mib=s['cache'],micro=s['micro'],ctx=s['ctx'],attempt=attempt+1,
                 status='interrupted')
        begin=time.monotonic()
        try:
            engine.start(s)
            row['status']='loaded'
            return
        except RuntimeError:
            oom=recent_oom(log,offset)
            row['status']='cuda_allocation_failure' if oom else 'load_failure'
            if attempt or not oom or engine.cancel.is_set():raise
            penalty=max(512,int(initial*.12))
            engine.message(f'CUDA allocation failed. Retrying once with {penalty} MiB extra headroom.')
            if engine.cancel.wait(2):raise InterruptedError('Stopped')
        finally:
            row['elapsed_s']=round(time.monotonic()-begin,3)
            try:
                with audit.open('a',encoding='utf8') as f:f.write(json.dumps(row)+'\n')
            except OSError:print('Could not save NVIDIA load report')

class Activity:
    """Sample independently of first-token latency. No prompt data."""
    def __init__(self,engine):
        import threading
        self.engine=engine
        self.done=threading.Event()
        self.summary={}
        self.thread=threading.Thread(target=self.run,daemon=True)

    def __enter__(self):
        self.start=time.monotonic()
        self.initial=self.disk()
        self.io_start=self.process_reads()
        self.thread.start()
        return self

    def process_reads(self):
        try:return self.engine.psutil.Process(self.engine.proc.pid).io_counters().read_bytes
        except (self.engine.psutil.Error,AttributeError,OSError):return None

    def disk(self):
        try:return self.engine.psutil.disk_io_counters()
        except (OSError,RuntimeError):return None

    def run(self):
        count=0
        util_sum=0
        peak=0
        minimum=None
        while not self.done.is_set():
            try:
                with self.engine._gpu_lock:
                    sample=self.engine._gpu_sample
                if sample and time.monotonic()-sample[0]<1:
                    _,total,free,util=sample[1]
                else:
                    _,total,free,util=self.engine.gpu_info()
                if total:
                    minimum=free if minimum is None else min(minimum,free)
                    peak=max(peak,total-free)
                    if util is not None:
                        count+=1
                        util_sum+=util
                    self.summary=dict(gpu_samples=count,min_free_vram_mib=minimum,
                                      sampled_device_used_mib=peak)
                    if count:self.summary['gpu_util_mean_pct']=round(util_sum/count,2)
            except (OSError,ValueError):pass
            self.done.wait(2.5)

    def __exit__(self,*exc):
        elapsed=max(.001,time.monotonic()-self.start)
        final=self.disk()
        self.done.set()
        self.thread.join(.2)
        result=self.summary.copy()
        if self.initial and final:
            reads=final.read_bytes-self.initial.read_bytes
            writes=final.write_bytes-self.initial.write_bytes
            if reads>=0 and writes>=0:
                result.update(host_read_bytes=reads,host_write_bytes=writes,
                              host_read_mb_s=round(reads/elapsed/1e6,2))
        end=self.process_reads()
        if self.io_start is not None and end is not None and end>=self.io_start:
            result['server_read_counter_delta']=end-self.io_start
            if os.name=='posix' and 'host_read_bytes' in result:
                result['host_minus_server_reads_estimate']=max(0,result['host_read_bytes']-result['server_read_counter_delta'])
        self.result=result
