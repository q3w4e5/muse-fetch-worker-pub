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
class H(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def send_json(self,code,obj):
        body=json.dumps(obj).encode(); self.send_response(code)
        self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        u=urllib.parse.urlparse(self.path); q=urllib.parse.parse_qs(u.query)
        if u.path=="/health": return self.send_json(200,{"ok":True,"service":"muse-fetch-worker"})
        if u.path!="/fetch": return self.send_json(404,{"error":"not found"})
        if TOKEN and q.get("token",[""])[0]!=TOKEN: return self.send_json(401,{"error":"bad token"})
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
if __name__=="__main__":
    ThreadingHTTPServer(("0.0.0.0",PORT),H).serve_forever()
