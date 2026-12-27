import os,json,httpx,time,threading,statistics,uuid
from concurrent.futures import ThreadPoolExecutor
from collections import defaultdict
from pathlib import Path
assert os.environ['PGDATABASE']=='fc_bench'
keys=json.loads(Path(os.environ['FC_KEYS']).read_text())
bar=threading.Barrier(20,timeout=120)
times=defaultdict(list);errors=[]
started=[]
def test(item):
    username,pw=item
    with httpx.Client(base_url='http://127.0.0.1:3160/api/',timeout=60,trust_env=False) as c:
        c.headers['X-CSRFToken']=c.get('csrf').json()['csrf']
        c.headers['X-CSRFToken']=c.post('login',json={'username':username,'password':pw}).json()['csrf']
        bar.wait();started.append(time.perf_counter())
        def measure(op,fn):
            t=time.perf_counter()
            res=fn()
            times[op].append((time.perf_counter()-t)*1000)
            res.raise_for_status()
            return res.json()
        for i in range(8):
            try:
                items=measure('registry',lambda:c.get('cases',params={'page':i+1,'sort':'kopecks'}))
                assert items['total']==500
                path='cases/'+items['items'][0]['id']
                detail=measure('detail',lambda:c.get(path))
                measure('comment',lambda:c.post(path+'/commands',json=dict(action='comment',text='Нагрузочная проверка',revision=detail['revision']),headers={'Idempotency-Key':str(uuid.uuid4())}))
            except Exception as e:errors.append(type(e).__name__)
with ThreadPoolExecutor(20) as pool:list(pool.map(test,keys.items()))
print(json.dumps(dict(users=len(keys),cases=10000,seconds=round(time.perf_counter()-min(started),2),errors=errors,results={k:dict(n=len(v),p50_ms=round(statistics.median(v),1),p95_ms=round(sorted(v)[int(len(v)*.95)-1],1)) for k,v in times.items()}),indent=2))
