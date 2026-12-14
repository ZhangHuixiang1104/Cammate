"""Headless layout check using real reply payloads and production render components.

This is a presentation fixture, not an authentication or paid-generation test.
"""

import argparse
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import threading
import tempfile
import time
from urllib.parse import urlsplit
import urllib.request
import websocket


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    out = args.output.resolve(); out.mkdir(parents=True, exist_ok=True)
    web = Path(__file__).resolve().parents[1] / "app/web"
    cases = json.loads(args.cases.read_text(encoding="utf-8"))["cases"]
    case = cases[0]
    turn = {"id": "layout-fixture", "goal": case["goal"], "status": "completed",
            "reply": case["reply"], "message": case["message"], "has_plan": False}
    fixture = """import {messages} from '/agent/assets/view-conversation.js';
import {installWorkspaceLayout} from '/agent/assets/layout.js';
document.body.classList.add('signed-in');
for(const id of ['boot','auth','welcome'])document.getElementById(id).classList.add('hidden');
for(const id of ['workspace-shell','send-form'])document.getElementById(id).classList.remove('hidden');
document.getElementById('title').textContent='青岛海边的一次拍摄';
document.getElementById('goal').value='只改成站姿，怎样拍自然一点？';
messages([TURN],()=>{});installWorkspaceLayout();window.fixtureReady=true;
""".replace("TURN", json.dumps(turn, ensure_ascii=False))

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_): pass
        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/fixture":
                data = (web/"agent.html").read_text(encoding="utf-8")
                import re
                data = re.sub(r'<script type="module" src="/agent/assets/agent.js[^\"]*"></script>',
                              '<script type="module" src="/fixture.js"></script>', data)
                body, mime = data.encode(), "text/html; charset=utf-8"
            elif path == "/fixture.js":
                body, mime = fixture.encode(), "application/javascript; charset=utf-8"
            elif path.startswith("/agent/assets/"):
                name = path.rsplit("/",1)[-1]
                if not name or "/" in name or ".." in name:
                    self.send_error(404); return
                candidates = [web/name, web/"agent"/name, web/"agent/styles"/name]
                source = next((p for p in candidates if p.is_file() and p.suffix in {".css", ".js"}), None)
                if source is None: self.send_error(404); return
                body, mime = source.read_bytes(), "text/css" if source.suffix==".css" else "application/javascript"
            else: self.send_error(404); return
            self.send_response(200); self.send_header("Content-Type",mime)
            self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1",0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    # Each run needs a fresh DevTools port file; a prior closed profile keeps
    # its old port and can otherwise race browser startup.
    profile = Path(tempfile.mkdtemp(prefix="chrome-", dir=out))
    browser_log = (out/"chrome.log").open("wb")
    chrome = subprocess.Popen([r"C:\Program Files\Google\Chrome\Application\chrome.exe", "--headless=new",
        "--disable-gpu", "--no-first-run", "--disable-extensions", "--remote-debugging-port=0",
        "--user-data-dir="+str(profile), "about:blank"],stdout=browser_log,stderr=browser_log)
    sock = None; seq = 0; errors=[]; checks=[]
    try:
        until = time.monotonic()+30
        while not (profile/"DevToolsActivePort").is_file():
            if chrome.poll() is not None: raise RuntimeError("headless browser exited: " + (out/"chrome.log").read_text(errors="replace")[-1200:])
            if time.monotonic()>until: raise TimeoutError("headless browser startup: " + (out/"chrome.log").read_text(errors="replace")[-1200:])
            time.sleep(.1)
        port=int((profile/"DevToolsActivePort").read_text().splitlines()[0])
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json") as r:
            target=next(p for p in json.load(r) if p["type"]=="page")
        sock=websocket.create_connection(target["webSocketDebuggerUrl"],timeout=20,suppress_origin=True)
        def call(method,params=None):
            nonlocal seq
            seq+=1; sock.send(json.dumps({"id":seq,"method":method,"params":params or {}}))
            while True:
                value=json.loads(sock.recv())
                if value.get("method")=="Runtime.exceptionThrown": errors.append(value["params"])
                if value.get("id")==seq:
                    if "error" in value: raise RuntimeError(value["error"])
                    return value.get("result",{})
        def js(expression):
            result=call("Runtime.evaluate",{"expression":expression,"returnByValue":True,"awaitPromise":True})
            if result.get("exceptionDetails"): raise RuntimeError(result["exceptionDetails"])
            return result.get("result",{}).get("value")
        call("Runtime.enable");call("Page.enable")
        for width,height,scale,embedded in [(390,844,1,False),(320,680,1,True),(360,740,1.5,True),(1024,800,1,False)]:
            call("Emulation.setDeviceMetricsOverride",{"width":width,"height":height,"deviceScaleFactor":1,"mobile":width<600})
            js("window.fixtureReady=false")
            call("Page.navigate",{"url":f"http://127.0.0.1:{server.server_port}/fixture"})
            until=time.monotonic()+10
            while not js("window.fixtureReady===true"):
                if time.monotonic()>until:raise TimeoutError("fixture modules did not load")
                time.sleep(.1)
            js(f"document.body.classList.toggle('embedded',{str(embedded).lower()});document.documentElement.style.fontSize='{16*scale}px'")
            if scale>1:js("document.querySelectorAll('.assistant-copy,.assistant-copy p,.answer-actions li').forEach(e=>e.style.fontSize='22px')")
            time.sleep(.25)
            geometry=js("""(()=>{const r=document.getElementById('conversation-scroll').getBoundingClientRect(),
              c=document.getElementById('send-form').getBoundingClientRect();return {
              width:innerWidth,scrollWidth:document.documentElement.scrollWidth,contentBottom:r.bottom,composerTop:c.top,
              actions:document.querySelectorAll('.answer-actions li').length,
              markdown:document.querySelector('.assistant-copy').textContent.includes('**'),
              weather:!!document.querySelector('.weather-evidence'),
              detailsOpen:[...document.querySelectorAll('.answer-details:not(.reference-evidence)')].some(e=>e.open)}})()""")
            assert geometry["scrollWidth"]<=width and geometry["contentBottom"]<=geometry["composerTop"]+1,geometry
            assert geometry["actions"]<=3 and not geometry["markdown"] and geometry["weather"] and not geometry["detailsOpen"],geometry
            data=call("Page.captureScreenshot",{"format":"png","captureBeyondViewport":False})
            (out/f"answer-{width}-{scale}.png").write_bytes(base64.b64decode(data["data"]))
            checks.append(geometry)
        assert not errors,errors
        (out/"verification.json").write_text(json.dumps({"ok":True,"checks":checks,"scope":"actual renderer and real reply payload; presentation fixture"},indent=2),encoding="utf-8")
        print(json.dumps({"ok":True,"checks":checks}))
    finally:
        if sock:sock.close()
        if chrome.poll() is None:
            subprocess.run(["taskkill", "/PID", str(chrome.pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
            chrome.wait(timeout=10)
        browser_log.close();server.shutdown();server.server_close()


if __name__=="__main__": main()
