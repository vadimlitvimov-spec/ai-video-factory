"""Temporary loopback-only UI test harness for the existing static files.
SSH forwards localhost:18896 to the isolated service; production auth is untouched.
Never deploy this test harness as a public service.
"""
import http.server
import urllib.request
import urllib.error
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]/'web'

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def handle_request(self):
        if self.headers.get('Origin') not in (None,'http://127.0.0.1:18897'):
            self.send_error(403);return
        if self.path=='/compact':
            self.send_response(200)
            self.send_header('Content-Type','text/html; charset=utf-8')
            self.end_headers()
            self.wfile.write(b'<!doctype html><title>390px layout check</title><body style="margin:0;background:#f8fafc;display:flex;justify-content:center"><iframe title="Mobile image panel" src="/" style="width:390px;height:680px;border:1px solid #e2e8f0"></iframe></body>')
            return
        if self.path.startswith('/api/images/'):
            data=self.rfile.read(int(self.headers.get('Content-Length',0))) if self.command!='GET' else None
            request=urllib.request.Request('http://127.0.0.1:18896'+self.path,data=data,method=self.command,
                headers={k:v for k,v in self.headers.items() if k.lower() in ('content-type','accept')})
            try:response=urllib.request.urlopen(request,timeout=170)
            except urllib.error.HTTPError as e:response=e
            self.send_response(response.status)
            for k in ('Content-Type','Content-Disposition'):
                if response.headers.get(k):self.send_header(k,response.headers[k])
            self.end_headers();self.wfile.write(response.read());return
        name={'/':'index.html','/images/':'index.html','/app.js':'app.js','/viewer.js':'viewer.js','/style.css':'style.css','/layout.js':'layout.js'}.get(self.path)
        if name is None:self.send_error(404);return
        self.send_response(200)
        self.send_header('Content-Type',{'index.html':'text/html; charset=utf-8','app.js':'text/javascript; charset=utf-8','viewer.js':'text/javascript; charset=utf-8','style.css':'text/css; charset=utf-8','layout.js':'text/javascript; charset=utf-8'}[name])
        self.end_headers();self.wfile.write((ROOT/name).read_bytes())
    do_GET=handle_request
    do_POST=handle_request
    do_PATCH=handle_request
    do_DELETE=handle_request

http.server.ThreadingHTTPServer(('127.0.0.1',18897),Handler).serve_forever()
