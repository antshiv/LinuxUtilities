import subprocess as sp,time,json,sys,wave,hashlib
from pathlib import Path
b=Path(sys.argv[1]).resolve()
plan=json.load(open('plan.json'))
t=time.monotonic()
p=sp.Popen([b/'native-kokoro-dispatch',b,'--session'],stdin=sp.PIPE,stdout=sp.PIPE,text=True)
assert p.stdout.readline().strip()=='READY\tloads=1'
print('startup',round(time.monotonic()-t,3),flush=True)
for trial in range(3):
 t=time.monotonic();audio=0;arr=[];hashes=[]
 for i,c in enumerate(plan['chunks']):
  out=Path.cwd()/f'{trial}-{i}.wav'
  print('RUN',out,7+i,','.join(map(str,c['phoneme_ids'])),sep='\t',file=p.stdin,flush=True)
  response=p.stdout.readline().strip().split('\t')
  assert response[0]=='WAV_READY', response
  with wave.open(str(out)) as w:
   assert w.getnframes()==int(response[1]) and w.getframerate()==24000
   arr.append([round(time.monotonic()-t,3),audio]);audio+=w.getnframes()/24000
  hashes.append(hashlib.sha256(out.read_bytes()).hexdigest())
 print(json.dumps(dict(first=arr[0][0],total=round(time.monotonic()-t,3),audio=audio,arrivals=arr,hashes=hashes)),flush=True)
p.stdin.close();p.wait()
