import concurrent.futures as cf, json,urllib.request as u
repos="""Qwen/Qwen2.5-Coder-0.5B-Instruct-GGUF Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF Qwen/Qwen2.5-Coder-3B-Instruct-GGUF Qwen/Qwen2.5-Coder-7B-Instruct-GGUF Qwen/Qwen2.5-Coder-14B-Instruct-GGUF Qwen/Qwen2.5-Coder-32B-Instruct-GGUF unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF unsloth/Qwen4-35B-A3B-GGUF unsloth/gpt-oss-20b-GGUF unsloth/Qwen3.5-9B-GGUF unsloth/Devstral-Small-2507-GGUF unsloth/Qwen3-Coder-Next-GGUF deepseek-ai/DeepSeek-V4.1-Flash-1214 Qwen/Qwen4-35B-A3B Qwen/Qwen3-Coder-30B-A3B-Instruct Qwen/Qwen3-Coder-Next openai/gpt-oss-20b openai/gpt-oss-120b Qwen/Qwen3-235B-A22B-Instruct-2507 meta-llama/Llama-3.3-70B-Instruct meta-llama/Llama-3.1-405B-Instruct mistralai/Codestral-22B-v0.1 mistralai/Mixtral-8x7B-Instruct-v0.1 mistralai/Devstral-Small-2507 deepseek-ai/DeepSeek-Coder-V2-Instruct deepseek-ai/DeepSeek-V3.2 google/gemma-3-27b-it zai-org/GLM-4.5-Air moonshotai/Kimi-K2-Instruct MiniMaxAI/MiniMax-M2 nvidia/NVIDIA-Nemotron-3-Nano-30B-A3B-BF16 microsoft/bitnet-b1.58-2B-4T""".split()
def one(repo):
 try:
  r=json.load(u.urlopen('https://huggingface.co/api/models/'+repo+('?blobs=true' if 'GGUF' in repo else ''),timeout=30))
  files=[f for f in r['siblings'] if f['rfilename'].lower().endswith(('-q4_k_m.gguf','-q3_k_m.gguf','-q5_k_m.gguf','-mxfp4.gguf','-iq2_xxs.gguf','-ud-q3_k_xl.gguf'))]
  return dict(repo=repo,sha=r['sha'],license=r.get('cardData',{}).get('license'),params=r.get('safetensors',{}).get('total'),arch=r.get('config',{}).get('model_type'),files=files)
 except Exception as e:print(repo,e)
with cf.ThreadPoolExecutor(6) as pool:json.dump(list(filter(bool,pool.map(one,repos))),open('survey.json','w'),indent=2)
