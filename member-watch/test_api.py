import os, json, threading, tempfile
from http.server import BaseHTTPRequestHandler, HTTPServer
calls=[]
class H(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        calls.append((self.headers.get("x-api-key"),self.headers.get("anthropic-version"),body))
        n=len(calls)
        if n==1:   # first reply pauses mid-search
            out={"stop_reason":"pause_turn","content":[{"type":"server_tool_use","id":"s1","name":"web_search","input":{"query":"x"}},
                 {"type":"web_search_tool_result","tool_use_id":"s1","content":[{"type":"web_search_result","url":"https://www.reuters.com/a/?utm_source=x","title":"t"}]}],
                 "usage":{"input_tokens":10,"output_tokens":5,"server_tool_use":{"web_search_requests":1}}}
        else:
            txt='Here you go:\n```json\n'+json.dumps({"items":[{"category":"news","date":"2026-11-29","title":"T","summary":"S","why":"W","impact":"FYI","source":"Reuters","url":"https://reuters.com/a"}],"headline":"h","activity_summary":"a","risk_level":"Watch","risk_score":30,"risk_summary":"r","next_step":"n"})+'\n```'
            out={"stop_reason":"end_turn","content":[{"type":"text","text":txt}],"usage":{"input_tokens":20,"output_tokens":9,"server_tool_use":{"web_search_requests":2}}}
        b=json.dumps(out).encode(); self.send_response(200); self.send_header("content-type","application/json"); self.send_header("content-length",str(len(b))); self.end_headers(); self.wfile.write(b)
srv=HTTPServer(("127.0.0.1",0),H); threading.Thread(target=srv.serve_forever,daemon=True).start()
os.environ["ANTHROPIC_API_URL"]=f"http://127.0.0.1:{srv.server_port}/v1/messages"
os.environ["DB_PATH"]=os.path.join(tempfile.mkdtemp(),"t.db")
import sweep
m={"company":"Acme","board_rep":"","sector":"","id":"acme"}
parsed,urls,usage=sweep.research(m,[],10,"KEY")
assert calls[0][0]=="KEY" and calls[0][1]=="2023-06-01"
assert calls[0][2]["tools"][0]["type"]=="web_search_20250305" and calls[0][2]["model"]=="claude-sonnet-5-5"
assert calls[1][2]["messages"][1]["role"]=="assistant"          # pause_turn continued with the assistant turn
assert usage=={"in":30,"out":14,"searches":3}, usage
assert parsed["items"][0]["url"]=="https://reuters.com/a"
assert "https://reuters.com/a" in urls                      # tracking params stripped
good=sweep.valid_items({"items":[dict(parsed["items"][0],url="https://reuters.com/a/")]},urls,set(),10)
print("api path ok; kept", len(good), "(www./non-www mismatch means:", "kept" if good else "dropped", ")")
