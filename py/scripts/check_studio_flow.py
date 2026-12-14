"""正式网页组件的隔离交互验收；只使用标注的测试图片和模拟任务，不调用模型。"""
import argparse
import base64
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import io
import json
from pathlib import Path
import threading
from urllib.parse import urlsplit
from PIL import Image,ImageDraw
from ui_check_support import UiBrowser


def main():
    parser=argparse.ArgumentParser();parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--serve-only",action="store_true");parser.add_argument("--port",type=int,default=0)
    args=parser.parse_args()
    web=Path(__file__).resolve().parents[1]/"app/web"
    image=Image.new("RGB",(600,800),"#d2c9b5")
    draw=ImageDraw.Draw(image);draw.rectangle((0,420,600,800),fill="#748775")
    draw.ellipse((230,180,370,320),fill="#ede4d2");draw.rectangle((215,320,385,650),fill="#a07841")
    draw.text((20,20),"UI TEST IMAGE - NOT AI OUTPUT",fill="black")
    stream=io.BytesIO();image.save(stream,"WEBP");photo=stream.getvalue()
    reply={"summary":"先调整拍摄距离，让脸部比例更自然。","actions":["往后退一点，再重新构图。","把人物放在画面中间附近。"],
           "follow_up":"","details":"这是界面验收用的示例文本，不是实时模型结论。","evidence":[]}
    turn={"id":"run-fixture","goal":"这张照片怎么拍更自然？","status":"completed","message":reply["summary"],
          "reply":reply,"has_plan":False,"image_url":"/agent/runs/run-fixture/photo"}
    jobs={
      42:{"job_id":42,"title":"人物与参考图融合","status":"success","result_url":"/agent/jobs/42/image",
          "can_retry":False,"can_cancel":False,"error_message":"","created_at":1796260000,"implementation_status":"ready"},
      43:{"job_id":43,"title":"双人合创","status":"queued","result_url":None,
          "can_retry":False,"can_cancel":True,"error_message":"","created_at":1796260000},
      44:{"job_id":44,"title":"人物与参考图融合","status":"failed","result_url":None,
          "can_retry":True,"can_cancel":False,"error_message":"图片服务暂时不可用","created_at":1796260000}}
    requests=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def send(self,body,mime="application/json",status=200):
            if not isinstance(body,bytes):body=json.dumps(body,ensure_ascii=False).encode()
            self.send_response(status);self.send_header("Content-Type",mime)
            self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
        def do_GET(self):
            path=urlsplit(self.path).path;requests.append((path,self.headers.get("Authorization")))
            if path in ("/fixture","/agent/ui"):
                html=(web/"agent.html").read_text(encoding="utf-8")
                section="tasks" if "tasks" in self.path else "chat"
                if path=="/fixture":
                    html=html.replace("<head>","<head><script>window.__cammateSession="+json.dumps({"token":"ui-fixture-token","section":section})+";</script>",1)
                return self.send(html.encode(),"text/html; charset=utf-8")
            if path.startswith("/agent/assets/"):
                name=path.rsplit("/",1)[-1]
                if ".." in name:return self.send({},status=404)
                source=next((p for p in (web/name,web/"agent"/name,web/"agent/styles"/name) if p.is_file() and p.suffix in {".js",".css"}),None)
                if source:return self.send(source.read_bytes(),"application/javascript" if source.suffix==".js" else "text/css")
            if path=="/community/feed":return self.send({"items":[],"next_cursor":None})
            if path=="/community/recommendations":return self.send({"items":[]})
            if path.startswith("/community/jobs/"):
                value=jobs[int(path.rsplit("/",1)[-1])]
                return self.send({**value,"job_type":"compose","priority":100,"retry_count":0,"max_retries":1,
                    "created_at":1796260000,"updated_at":1796260000,"progress":100,
                    "implementation_status":"ready","provider":"ui-test","model":"fixture",
                    "composed_image_base64":base64.b64encode(photo).decode(),"placeholder_notes":[]})
            if path=="/auth/me":return self.send({"id":1,"nickname":"界面验收","email":"ui@example.invalid"})
            if path=="/agent/conversations":return self.send({"items":[{"id":"conversation-fixture","title":"图片对话"}]})
            if path=="/agent/conversations/conversation-fixture":
                return self.send({"id":"conversation-fixture","title":"图片对话","latest_run_id":"run-fixture","has_photo":False,"turns":[turn]})
            if path=="/agent/runs/run-fixture":
                return self.send({"run_id":"run-fixture","status":"completed","message":reply["summary"],"reply":reply,
                                  "steps":[],"job_id":None,"plan":None,"expires_at":9999999999})
            if path in ("/agent/runs/run-fixture/photo","/agent/jobs/42/image"):
                if self.headers.get("Authorization")!="Bearer ui-fixture-token":return self.send({},status=401)
                return self.send(photo,"image/webp")
            if path=="/community/creative/jobs":return self.send({"items":[{**v,"thumbnail_url":None} for v in jobs.values()],"next_cursor":None})
            if path.startswith("/agent/creations/"):
                return self.send(jobs[int(path.rsplit("/",1)[-1])])
            return self.send({},status=404)
        def do_POST(self):
            path=urlsplit(self.path).path
            body=json.loads(self.rfile.read(int(self.headers.get("Content-Length","0"))) or b"{}")
            if path in ("/auth/login","/auth/register"):
                return self.send({"bearer_token":"ui-fixture-token","token_type":"Bearer","expires_in":3600,
                    "user":{"id":1,"email":"qa@example.invalid","nickname":"界面验收","bio":"","avatar_url":None}})
            if path=="/scene/detect":
                return self.send({"scene":"portrait","confidence":.88,"mode":"portrait",
                    "bbox_norm":[.35,.25,.65,.65],"center_norm":[.5,.45]})
            if path.startswith("/agent/jobs/"):
                ident=int(path.split("/")[3]);action=path.rsplit("/",1)[-1]
                jobs[ident].update(status="queued" if action=="retry" else "canceled",
                    can_retry=False,can_cancel=action=="retry",error_message="")
                return self.send(jobs[ident])
            return self.send({},status=404)

    server=ThreadingHTTPServer(("127.0.0.1",args.port),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    checks=[]
    if args.serve_only:
        print(json.dumps({"fixture_port":server.server_port,"private_data":False,"paid_model_calls":0}),flush=True)
        try:threading.Event().wait()
        finally:server.shutdown();server.server_close()
        return
    try:
        with UiBrowser(args.output) as b:
            b.size(390,844)
            b.call("Page.navigate",{"url":f"http://127.0.0.1:{server.server_port}/fixture?chat"})
            b.wait("document.querySelector('.message-photo img')?.naturalWidth>0")
            assert b.js("document.querySelector('.user-row').querySelector('.message-photo')!==null")
            b.js("document.querySelector('.message-photo').click()")
            b.wait("document.querySelector('.photo-viewer')?.open===true")
            b.screenshot("message-photo-preview.png")
            b.js("document.querySelector('.photo-viewer button').click()")
            b.screenshot("photo-conversation.png")
            checks.append("图片在对应提问上方、鉴权加载、点击查看及关闭")
            b.js("document.querySelector('[data-tab=tasks]').click()")
            b.wait("document.querySelectorAll('.creation-item').length===3")
            b.screenshot("creation-records.png")
            b.js("document.querySelectorAll('.creation-item')[0].click()")
            b.wait("!document.getElementById('job-page').classList.contains('hidden') && document.getElementById('result').naturalWidth>0")
            assert b.js("document.getElementById('send-form').classList.contains('hidden')")
            b.screenshot("creation-result.png")
            checks.append("记录点击进入独立详情、结果可见、详情不显示聊天输入框")
            b.js("document.getElementById('back-from-job').click()")
            b.wait("document.querySelectorAll('.creation-item').length===3")
            b.js("document.querySelectorAll('.creation-item')[1].click()")
            b.wait("document.getElementById('job-title').textContent.includes('排队') || document.getElementById('job-title').textContent.includes('等待')")
            assert b.js("!document.getElementById('cancel-job').classList.contains('hidden')")
            checks.append("排队任务展示取消入口")
            b.js("document.getElementById('back-from-job').click()")
            b.wait("document.querySelectorAll('.creation-item').length===3")
            b.js("document.querySelectorAll('.creation-item')[2].click()")
            b.wait("!document.getElementById('retry-job').classList.contains('hidden')")
            b.screenshot("creation-failed.png")
            checks.append("可重试失败状态展示重试入口")
            b.size(320,680)
            b.js("document.documentElement.style.fontSize='22px'")
            assert b.js("document.documentElement.scrollWidth<=innerWidth")
            assert not b.errors,b.errors
            private=[value for value in requests if value[0].endswith('/photo') or value[0].endswith('/image')]
            assert private and all(auth=="Bearer ui-fixture-token" for _,auth in private)
            checks.append("窄屏大字号无横向溢出、图片请求均带鉴权、无JS异常")
    finally:server.shutdown();server.server_close()
    report={"ok":True,"scope":"正式组件＋隔离接口与测试图片；不代表手机硬件或云端出图验收",
            "checks":checks,"paid_model_calls":0}
    args.output.mkdir(parents=True,exist_ok=True)
    (args.output/"verification.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False))


if __name__=="__main__":main()
