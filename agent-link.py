"""Run on the coordinator. Requires SSH server on the trusted helper machine."""
import re,secrets,subprocess,sys
if '--key' in sys.argv:
    print(secrets.token_urlsafe(32))
    input('Copy this private key to both helper prompts. Press Enter to close.')
    sys.exit()
host=input('Worker SSH login (user@hostname or SSH alias): ').strip()
if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*(?:@[A-Za-z0-9_][A-Za-z0-9_.-]*)?',host):
    sys.exit('Use an SSH alias or user@hostname.')
args=['ssh','-N','-o','ExitOnForwardFailure=yes','-o','ServerAliveInterval=20']
for port,target in ([(50053,50052)] if '--rpc' in sys.argv else [(p,p) for p in range(17901,17905)]):
    args+=['-L',f'127.0.0.1:{port}:127.0.0.1:{target}']
print('Keep this window open during use. Ctrl+C disconnects.')
sys.exit(subprocess.call(args+[host]))
