#!/usr/bin/python3 -I
"""Hace de ~/.config/blazt/telegram en las pruebas: apunta en «pedido» lo que se le pide y contesta como Telegram. Los archivos de al lado (sin_red, prisa, entra.json…) deciden cómo le va."""
import json, os, sys, time
D = os.path.dirname(os.path.abspath(__file__)); m = sys.argv[1]; c = dict(json.loads(l.partition(" = ")[2]).split("=", 1) for l in sys.stdin.read().splitlines() if l.startswith("data-urlencode")); print(4242, flush=True)
def esta(f): return os.path.exists(f"{D}/{f}")
def di(r=True, **k): print(json.dumps(dict(ok=True, result=r) if not k else dict(ok=False, **k)))
with open(f"{D}/pedido", "a") as f: f.write(json.dumps([m, c]) + "\n")
n = len(open(f"{D}/pedido").readlines())
if esta("sin_red"): sys.exit(7)
if m == "getMe": di(dict(has_topics_enabled=esta("temas")))
elif m == "setMySettings": open(f"{D}/temas", "w"); di()
elif m == "createForumTopic": di(dict(message_thread_id=1000 + n, name=c["name"]))
elif m == "sendMessage" and c.get("message_thread_id") and esta("borrado_" + c["message_thread_id"]): di(error_code=400, description="Bad Request: message thread not found")
elif m == "sendMessage" and esta("prisa"): os.remove(f"{D}/prisa"); di(error_code=429, description="Too Many Requests", parameters=dict(retry_after=0))
elif m == "getUpdates":
    for _ in range(500):
        if esta("entra.json"): r = json.load(open(f"{D}/entra.json")); os.remove(f"{D}/entra.json"); di(r); break
        time.sleep(.1)
    else: di([])
else: di(dict(message_id=n))
