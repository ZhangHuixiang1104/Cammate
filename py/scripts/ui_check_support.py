"""只用于隔离界面验收的无界面浏览器，不使用用户浏览器资料。"""
import base64
import json
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.request
import websocket


class UiBrowser:
    def __init__(self, output):
        self.output=Path(output).resolve();self.output.mkdir(parents=True,exist_ok=True)
        self.profile=Path(tempfile.mkdtemp(prefix="browser-",dir=self.output))
        self.log=(self.output/"browser.log").open("wb")
        self.process=subprocess.Popen([r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            "--headless=new","--disable-gpu","--no-first-run","--disable-extensions",
            "--remote-debugging-port=0","--user-data-dir="+str(self.profile),"about:blank"],
            stdout=self.log,stderr=self.log)
        self.socket=None;self.sequence=0;self.errors=[]

    def __enter__(self):
        try:
            until=time.monotonic()+30
            while not (self.profile/"DevToolsActivePort").exists():
                if self.process.poll() is not None or time.monotonic()>until:
                    raise RuntimeError("界面检查浏览器启动失败")
                time.sleep(.1)
            port=int((self.profile/"DevToolsActivePort").read_text().splitlines()[0])
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json") as response:
                target=next(v for v in json.load(response) if v["type"]=="page")
            self.socket=websocket.create_connection(target["webSocketDebuggerUrl"],timeout=20,suppress_origin=True)
            self.call("Runtime.enable");self.call("Page.enable")
            return self
        except BaseException:
            self.__exit__(None,None,None);raise

    def call(self, method, params=None):
        self.sequence+=1
        self.socket.send(json.dumps({"id":self.sequence,"method":method,"params":params or {}}))
        while True:
            value=json.loads(self.socket.recv())
            if value.get("method")=="Runtime.exceptionThrown":self.errors.append(value["params"])
            if value.get("id")==self.sequence:
                if "error" in value:raise RuntimeError(value["error"])
                return value.get("result",{})

    def js(self, expression):
        value=self.call("Runtime.evaluate",{"expression":expression,"returnByValue":True,"awaitPromise":True})
        if value.get("exceptionDetails"):raise RuntimeError(value["exceptionDetails"])
        return value.get("result",{}).get("value")

    def wait(self, expression):
        until=time.monotonic()+15
        while not self.js(expression):
            if time.monotonic()>until:raise TimeoutError(expression)
            time.sleep(.1)

    def size(self,width,height):
        self.call("Emulation.setDeviceMetricsOverride",{"width":width,"height":height,"deviceScaleFactor":1,"mobile":True})

    def screenshot(self,name):
        data=self.call("Page.captureScreenshot",{"format":"png","captureBeyondViewport":False})
        (self.output/name).write_bytes(base64.b64decode(data["data"]))

    def __exit__(self,*args):
        if self.socket:
            try:self.socket.send(json.dumps({"id":99999,"method":"Browser.close"}))
            except Exception:pass
            self.socket.close()
        if self.process.poll() is None:
            killed=subprocess.run(["taskkill","/PID",str(self.process.pid),"/T","/F"],
                                  capture_output=True,timeout=10)
            check=subprocess.run(["powershell.exe","-NoProfile","-Command",
                 " $p=Get-Process -Id "+str(self.process.pid)+" -ErrorAction SilentlyContinue; if ($p -and -not $p.HasExited) { Stop-Process -Id "+str(self.process.pid)+" -Force -ErrorAction SilentlyContinue; $p.WaitForExit(3000) | Out-Null; if (-not $p.HasExited) { exit 1 } }; exit 0" ],
                capture_output=True,timeout=10)
            if check.returncode:raise RuntimeError("本次界面检查浏览器未退出 pid="+str(self.process.pid)+" kill="+str(killed.returncode)+" "+killed.stderr.decode(errors="replace")[-700:])
            self.process.returncode=0
        self.log.close()
