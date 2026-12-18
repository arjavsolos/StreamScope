"""Generate deterministic AXIS samples, simulate and check every rising edge."""
from pathlib import Path
import random, shutil, subprocess, csv, sys
root = Path(__file__).resolve().parent
rst = (0,0,0,0,0,0,0)
def samples(b):
    # reset_n clear valid ready last keep data
    full = (1<<b)-1
    def x(data, ready=1, last=0, keep=full):
        return (1,0,1,ready,last,keep,data)
    yield from [rst,x(10),x(20,0),x(20,0),x(20),x(30,1,1,1),
                x(40,0),x(41),x(50,0),x(50,1,1)]
    yield from [rst,x(1,0),(1,0,0,1,0,0,0),rst,x(1,0),x(1,1,1),
                rst,x(0,0,0,0),x(255,1,0,0),x(2,0),x(2,1,0,0),
                rst,x(1,0),x(2,1,1), (1,1,1,1,1,1,1)]
    yield from [x(1,1,1)]*300
    yield from [rst]+[x(3,0)]*300+[x(4)]
    r=random.Random(402+b)
    prev=rst
    for i in range(10000):
        if i%251==0:
            row=rst
        elif i%113==0:
            row=(1,1,0,0,0,0,0)
        elif prev[2:4]==(1,0) and r.random()<0.92:
            row=prev[:3]+(r.randrange(2),)+prev[4:]
        else:
            row=(1,0,r.randrange(2),r.randrange(2),r.randrange(2),
                 r.getrandbits(b),r.getrandbits(8*b))
        yield row
        prev=row

def model(rows,w):
    limit=(1<<w)-1
    for reset,clear,v,r,last,k,d in rows:
        if not reset or clear:
            t=n=p=size=s=peak=run=code=when=0
            pending=None
        else:
            t+=1
            if pending and not code:
                old,last0,keep0=pending
                mask=sum(255<<(8*j) for j in range(keep0.bit_length()) if keep0>>j&1)
                code=1 if not v else 2*int((last,k)!=(last0,keep0))+4*bool((old^d)&mask)
                if code: when=t
            pending=(d,last,k) if v and not r else None
            run=run+1 if pending else 0
            peak=max(peak,run)
            s+=int(bool(pending))
            if v and r:
                n+=1
                p+=last
                size+=bin(k).count('1')
        yield [min(limit,z) for z in (t,n,p,size,s,peak,code,when)]+[int(max(t,size)>limit)]

def verify(b,w):
    folder=root/'build'/f'{b}_{w}'
    folder.mkdir(parents=True,exist_ok=True)
    rows=list(samples(b))
    (folder/'stim.txt').write_text(''.join('%d %d %d %d %d %x %x\n'%row for row in rows))
    v=shutil.which('verilator') or shutil.which('verilator-cli')
    if not v: sys.exit('Install Verilator 5 first. See README.md.')
    with (folder/'compile.log').open('w') as log:
        subprocess.run([v,'--binary','--timing','-j','2','--top-module','tb',
                        f'-GB={b}',f'-GW={w}',str(root/'rtl/axis_monitor.sv'),
                        str(root/'tests/tb.sv')],cwd=folder,stdout=log,check=True)
        subprocess.run(['./obj_dir/Vtb'],cwd=folder,stdout=log,check=True)
    actual=[list(map(int,line.split())) for line in (folder/'actual.txt').read_text().splitlines()]
    if len(actual)!=len(rows): raise ValueError('Incomplete simulation')
    for i,(a,e) in enumerate(zip(actual,model(rows,w))):
        if a!=e: raise ValueError((b,w,i,rows[i],a,e))
    if (b,w)==(4,32):
        with (root/'results/demo.csv').open('w',newline='') as f:
            out=csv.writer(f)
            out.writerow('reset_n clear valid ready last keep data cycles beats packets bytes stalls longest fault first_cycle saturated'.split())
            for row,a in zip(rows[:10],actual): out.writerow(list(row)+a)
    return f'PASS  data={8*b} bits  counters={w} bits  edges={len(rows)}'
if __name__=='__main__':
    (root/'results').mkdir(exist_ok=True)
    report=[]
    for b,w in [(4,32),(1,8),(8,32),(3,5)]:
        report.append(verify(b,w))
        print(report[-1],flush=True)
    (root/'results/checks.txt').write_text('\n'.join(report)+'\n')
