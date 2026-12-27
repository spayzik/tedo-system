"""Local read-only HTTP check inside the web container."""
import http.client
import re
def check(path,status):
    c=http.client.HTTPConnection('127.0.0.1',3100,timeout=10)
    c.request("GET",path,headers={"X-Forwarded-Proto":"https"})
    response=c.getresponse()
    content=response.read()
    if response.status!=status:
        raise SystemExit(f'{path} HTTP {response.status}')
    print(path,response.status)
    return content
check('/ready',200)
check('/api/cases',401)
links=re.findall(r'(?:src|href)="(/assets/[^"]+)"',check('/',200).decode())
assert len(links)>=2
for link in links:check(link,200)
