#!/usr/bin/env python3
import os, re, json, socket, ipaddress, urllib.request, urllib.parse, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
TOKEN=os.environ.get("FETCH_TOKEN",""); PORT=int(os.environ.get("PORT","8080"))
def public_host(host):
    try: infos=socket.getaddrinfo(host,None)
    except Exception: return False
    for info in infos:
        ip=ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved: return False
    return True
def http_json(method,url,headers,body=None,timeout=60):
    data=json.dumps(body).encode() if body is not None else None
    req=urllib.request.Request(url,data=data,method=method,headers=headers)
    try:
        with urllib.request.urlopen(req,timeout=timeout) as r:
            return r.status,json.loads(r.read().decode("utf-8","ignore") or "{}")
    except urllib.error.HTTPError as e:
        try: return e.code,json.loads(e.read().decode("utf-8","ignore") or "{}")
        except Exception: return e.code,{}
    except Exception as e: return 0,{"error":type(e).__name__}
class H(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def send_json(self,code,obj):
        body=json.dumps(obj).encode(); self.send_response(code)
        self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        u=urllib.parse.urlparse(self.path); q=urllib.parse.parse_qs(u.query)
        if u.path=="/health":
            return self.send_json(200,{"ok":True,"service":"muse-fetch-worker","keys":{k:bool(os.environ.get(k)) for k in ("STEEL_API_KEY","GEMINI_API_KEY","E2B_API_KEY")},"steel_key_len":len(os.environ.get("STEEL_API_KEY","")),"steel_key_head":os.environ.get("STEEL_API_KEY","")[:7],"steel_key_tail":os.environ.get("STEEL_API_KEY","")[-4:]})
        if TOKEN and q.get("token",[""])[0]!=TOKEN: return self.send_json(401,{"error":"bad token"})
        if u.path=="/fetch": return self.fetch(q)
        if u.path=="/steel": return self.steel(q)
        if u.path=="/gemini": return self.gemini(q)
        if u.path=="/e2b": return self.e2b(q)
        return self.send_json(404,{"error":"not found"})
    def fetch(self,q):
        url=q.get("url",[""])[0]; p=urllib.parse.urlparse(url)
        if p.scheme not in ("http","https") or not p.hostname or not public_host(p.hostname):
            return self.send_json(400,{"error":"bad url"})
        req=urllib.request.Request(url,headers={"User-Agent":"Mozilla/5.0 (compatible; MuseFetch/1.0)"})
        try:
            with urllib.request.urlopen(req,timeout=15) as r:
                html=r.read(600000).decode("utf-8","ignore")
                m=re.search(r"<title[^>]*>(.*?)</title>",html,re.I|re.S)
                title=re.sub(r"\s+"," ",m.group(1)).strip()[:200] if m else ""
                text=re.sub(r"<script.*?</script>|<style.*?</style>"," ",html,flags=re.I|re.S)
                text=re.sub(r"\s+"," ",re.sub(r"<[^>]+>"," ",text)).strip()
                return self.send_json(200,{"status":r.status,"final_url":r.geturl(),"title":title,"text_len":len(text),"snippet":text[:300]})
        except urllib.error.HTTPError as e:
            return self.send_json(200,{"status":e.code,"final_url":url,"title":"","text_len":0,"snippet":""})
        except Exception as e:
            return self.send_json(200,{"status":0,"final_url":url,"error":type(e).__name__})
    def steel(self,q):
        key=os.environ.get("STEEL_API_KEY","")
        if not key: return self.send_json(503,{"error":"no steel key"})
        url=q.get("url",[""])[0]; p=urllib.parse.urlparse(url)
        if p.scheme not in ("http","https") or not p.hostname or not public_host(p.hostname):
            return self.send_json(400,{"error":"bad url"})
        status,j=http_json("POST","https://api.steel.dev/v1/scrape",{"Content-Type":"application/json","steel-api-key":key},{"url":url,"format":["markdown"],"projectId":os.environ.get("STEEL_PROJECT_ID","")},timeout=90)
        content=""
        if isinstance(j,dict):
            c=j.get("content") or {}
            content=(c.get("markdown") or "") if isinstance(c,dict) else (c if isinstance(c,str) else "")
        return self.send_json(200,{"api_status":status,"url":url,"text_len":len(content),"snippet":content[:300],"error":j if status!=200 else None})
    def gemini(self,q):
        key=os.environ.get("GEMINI_API_KEY","")
        if not key: return self.send_json(503,{"error":"no gemini key"})
        words=q.get("words",[""])[0][:4000]
        if not words: return self.send_json(400,{"error":"no words"})
        prompt=("For each keyword below, output one line: keyword | KEEP or DROP | one-line reason. KEEP = viable English content-site topic with search intent; DROP = local intent, transactional-only, or oversaturated head term. No intro.\n"+words)
        status,j=http_json("POST","https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent",{"Content-Type":"application/json","x-goog-api-key":key},{"contents":[{"parts":[{"text":prompt}]}]},timeout=60)
        text=""
        try: text=j["candidates"][0]["content"]["parts"][0]["text"]
        except Exception: pass
        return self.send_json(200,{"api_status":status,"text":text[:6000],"error":(j.get("error") or {}).get("message") if status!=200 else None})
    def e2b(self,q):
        key=os.environ.get("E2B_API_KEY","")
        if not key: return self.send_json(503,{"error":"no e2b key"})
        try:
            from e2b import Sandbox
        except Exception as e: return self.send_json(503,{"error":"e2b sdk missing: "+type(e).__name__})
        n=min(int(q.get("n",["10000"])[0]),200000)
        code=("import random,collections; random.seed(1); "+f"w=[f'word{{random.randrange(2000)}}' for _ in range({n})]; "+"c=collections.Counter(w); print(f'total={len(w)} unique={len(c)} top={c.most_common(3)}')")
        try:
            sbx=Sandbox.create(api_key=key,timeout=120)
            try:
                r=sbx.commands.run(f'python3 -c "{code}"',timeout=60)
                return self.send_json(200,{"sandbox_id":sbx.sandbox_id,"exit_code":r.exit_code,"stdout":(r.stdout or "")[:1000],"stderr":(r.stderr or "")[:500]})
            finally: sbx.kill()
        except Exception as e:
            return self.send_json(200,{"error":type(e).__name__+": "+str(e)[:300]})
if __name__=="__main__":
    ThreadingHTTPServer(("0.0.0.0",PORT),H).serve_forever()
