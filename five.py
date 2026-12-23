"""One explicit local measurement, separate from normal chat and tuning."""
import json
import socket
import time

import deep
import engine as e
import gpu671
import speed671

def run(mode):
    with socket.socket() as sock:
        if sock.connect_ex(('127.0.0.1',17842))==0:
            raise RuntimeError('Stop the running llama-server first.')
    custom=bool(e.cfg.get('custom_671'))
    if e.cfg['server_path'] and not custom:
        raise ValueError('Use the stock server or the experimental launcher.')
    trace=mode=='capture'
    e.cfg['deepseek'].update(trace=trace,renewal=mode=='renewal',draft_tokens=0,
                             ready_first=False,routing_plan=False)
    before=set(e.STATE.glob('routing-*.mct'))
    print('One 128-token coding completion. This may take a long time. Ctrl+C to stop.',flush=True)
    begin=time.monotonic()
    try:
        gpu671.launch(e,deep,'stream','five')
        load=time.monotonic()-begin
        cfg=e.active
        if trace and not cfg['cache']:
            raise RuntimeError('Tracing requires an active expert cache.')
        if mode=='renewal' and not cfg.get('renewal'):
            raise RuntimeError('No expert cache for renewal.')
        result=speed671.measure(speed671.PROMPTS[1],128)
        result.update(mode=mode,custom=custom,load_s=load,gpu=e.hardware()['gpu'],
                      requested_cache_mib=cfg['cache'],micro=cfg['micro'],context=cfg['ctx'],
                      model='deepseek',target_decode_tps=5,
                      request_tps=result['generated']/result['seconds'])
    finally:
        e.stop()
    path=e.STATE/f'five-{time.time_ns()}.json'
    files=list(set(e.STATE.glob('routing-*.mct'))-before)
    if trace:result['traces']=[f.name for f in files]
    path.write_text(json.dumps(result,indent=2))
    print(f"Decode {result['decode_tps']:.3f} tok/s. Whole request {result['request_tps']:.3f} tok/s. Load {load:.1f} s.")
    print('Saved',path)
    if trace:
        if not files:raise RuntimeError('No routing trace produced. Check state/engine.log.')
        import ceiling
        # Print sensitivity to bandwidth without assigning the drive a speed.
        for file in sorted(files,key=lambda f:f.stat().st_size,reverse=True):
            try:
                ceiling.report(file,7.0)
                break
            except (EOFError,ValueError) as exc:
                print(file.name,exc)
        else:raise RuntimeError('No complete trace. Timing retained.')
