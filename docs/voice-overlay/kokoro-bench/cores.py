"""Compare Kokoro CPU affinity for a fixed eight-piece speech plan."""
import json, os, time, wave, hashlib, sys, subprocess as sp, concurrent.futures as cf, queue
from pathlib import Path
host=sys.argv[1]
b=Path(sys.argv[2]).resolve()
plan=json.load(open('plan.json'))['chunks']
ref=[hashlib.sha256(Path(f'0-{i}.wav').read_bytes()).hexdigest() for i in range(len(plan))]
def launch(cpus):
 p=sp.Popen(['taskset','-c',','.join(map(str,cpus)),b/'native-kokoro-dispatch',b,'--session'],stdin=sp.PIPE,stdout=sp.PIPE,text=True)
 assert p.stdout.readline().strip()=='READY\tloads=1'
 return p
def loop(pair):
 j,p=pair
 i=j
 while True:
  out=Path.cwd()/f'core-{i}.wav'
  out.unlink(missing_ok=True)
  print('RUN',out,7+i,','.join(map(str,plan[i]['phoneme_ids'])),sep='\t',file=p.stdin,flush=True)
  response=p.stdout.readline().strip().split('\t')
  assert response[0]=='WAV_READY',response
  with wave.open(str(out)) as w:
   assert w.getnframes()==int(response[1]) and w.getframerate()==24000
   results[i]=[time.monotonic()-start,w.getnframes()/24000,hashlib.sha256(out.read_bytes()).hexdigest()==ref[i],j]
  try:i=tasks.get_nowait()
  except queue.Empty:break
P=list(range(0,16,2))
E=list(range(16,28))
def groups(cpu,n):
 return [cpu[i:i+n] for i in range(0,len(cpu),n)]
cases={'P-only':groups(P,2),'P+E':[P[2*i:2*i+2]+E[3*i:3*i+3] for i in range(4)],'all-28':[list(range(28))]*4} if host=='p3' else {'physical-16':groups(list(range(16)),4),'physical-16x8':groups(list(range(16)),2),'SMT-32': [list(range(32))]*4,'physical-16x2':groups(list(range(16)),8)}
if host == "ryzen": cases.update({'priority-6':[[0,1,2,3],[4,5,6,7],[8,9],[10,11],[12,13],[14,15]],'SMT-32x8':[list(range(32))]*8})
for name in (sys.argv[3:] or cases):
 masks=cases[name]
 with cf.ThreadPoolExecutor(len(masks)) as pool:
  begin=time.monotonic()
  workers=list(pool.map(launch,masks))
  cold=time.monotonic()-begin
  try:
   for trial in range(3):
    results=[None]*len(plan)
    tasks=queue.Queue()
    for i in range(len(workers),len(plan)): tasks.put(i)
    start=time.monotonic()
    list(pool.map(loop,enumerate(workers)))
    elapsed=time.monotonic()-start
    buffer={}
    for speed in [1,1.25,1.5,2]:
     offset=0;wait=0
     for t,s,_,j in results:
      wait=max(wait,t-offset/speed);offset+=s
     buffer[speed]=round(wait,3)
    print(json.dumps(dict(case=name,trial=trial,startup=round(cold,3),total=round(elapsed,3),first=round(results[0][0],3),audio=sum(x[1] for x in results),identical=sum(x[2] for x in results),buffer=buffer,load=os.getloadavg()[0],times=results)),flush=True)
  finally:
   for p in workers:p.stdin.close();p.wait()
