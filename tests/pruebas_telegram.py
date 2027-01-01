#!/usr/bin/python3
"""Telegram con un guion de mentira que apunta lo que se le pide: ni red ni bot de verdad."""
import io, json, os, shutil, subprocess, sys, tempfile, time, unittest
from contextlib import redirect_stdout

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
from blaztlib import windows as w
T = w.posix(w.entorno()["LOCALAPPDATA"]) + "/blazt/pruebas"; os.makedirs(T, exist_ok=True)      # aparte de lo tuyo, y con un camino corto: ahí va un zócalo
CASA = tempfile.mkdtemp(prefix="blazt-tg-", dir=T)
os.environ.update(LC_ALL="es_ES.UTF-8", BLAZT_CASA=CASA, BLAZT_STATE=f"{CASA}/estado", BLAZT_RUN=f"{CASA}/run", BLAZT_TMUX="blazt-prueba-tg"); sys.path.insert(0, f"{RAIZ}")
from blaztlib import chats as ch, telegram as tg

K = {n: ch.clave("claude", n) for n in ("uno", "dos")}


class Telegram(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(CASA, ignore_errors=True); [os.makedirs(f"{CASA}/{d}") for d in (".config/blazt", "estado", "run", "tienda", "juegos")]
        shutil.copy(f"{RAIZ}/tests/telegram_falso.py", tg.GUION); os.chmod(tg.GUION, 0o755); self.d = os.path.dirname(tg.GUION); os.environ["CLAUDE_CODE_SESSION_ID"] = "uno"
        c = lambda n, p, t: dict(clave=K[n], cli="claude", id=n, cwd=f"{CASA}/{p}", titulo=t, estado="abierto", visto=1)
        with open(ch.LISTA, "w") as f: json.dump(dict(v=1, chats=[c("uno", "tienda", "Fotos de la web"), c("dos", "juegos", "juegos")]), f)
        self.antes = tg._entrega, ch.vivos; self.dado = []

    def tearDown(self): tg._entrega, ch.vivos = self.antes

    @classmethod
    def tearDownClass(cls): shutil.rmtree(CASA, ignore_errors=True)

    def pedido(self, *que):
        """Lo que se le ha pedido a Telegram desde la última vez."""
        f = f"{self.d}/pedido"; r = [json.loads(l) for l in open(f)] if os.path.exists(f) else []; os.path.exists(f) and os.remove(f); return [x for x in r if not que or x[0] in que]
    def modo(self, m, hace=0): open(tg.MODO, "w").write(m + "\n"); os.utime(tg.MODO, (time.time() - hace,) * 2)
    def dice(self, *a):
        s = io.StringIO()
        with redirect_stdout(s): r = tg.dice(list(a))
        return r, s.getvalue()

    def test_el_boton_manda(self):
        """Apagado o solo avisando, lo que escriben los chats se queda en el ordenador."""
        for m in ("no", "avisa"): self.modo(m); r, s = self.dice("hola"); self.assertEqual(r, 1); self.assertIn("Díselo aquí", s)
        self.assertEqual(self.pedido(), []); os.remove(tg.MODO); self.assertEqual(tg.modo(), "no"); os.remove(tg.GUION); self.assertEqual(tg.modo(), "", "sin guion no hay botón")

    def test_cada_chat_en_su_hilo(self):
        tg.pon(["todo"]); p = self.pedido(); self.assertEqual([x[0] for x in p], ["getMe", "setMySettings", "createForumTopic", "createForumTopic"]); self.assertEqual([x[1].get("name") for x in p[2:]], ["tienda: Fotos de la web", "juegos"])
        self.assertEqual(p[1][1], {"has_topics_enabled": "true"}); h = tg.Memo().__enter__()["hilos"][K["uno"]][0]; r, s = self.dice("línea 1\nlínea 2"); self.assertEqual(r, 0); self.assertTrue(s.startswith("200\n") and "termina el turno" in s)
        self.assertEqual(self.pedido(), [["sendMessage", dict(message_thread_id=str(h), text="línea 1\nlínea 2")]]); self.assertGreater(tg.lee_json(tg.MEMO)["dicho"][K["uno"]], time.time() - 5)
        tg.pon(["todo"]); self.assertEqual(self.pedido(), [["getMe", {}]], "encenderlo otra vez no repite nada")

        open(f"{self.d}/prisa", "w").close(); self.assertEqual(self.dice("con prisa")[0], 0); self.assertEqual([x[0] for x in self.pedido()], ["sendMessage"] * 2, "si Telegram pide calma, espera y lo repite")
        open(f"{self.d}/borrado_{h}", "w").close(); self.assertEqual(self.dice("sigo aquí")[0], 0); p = self.pedido(); self.assertEqual([x[0] for x in p], ["sendMessage", "createForumTopic", "sendMessage"], "si has borrado el hilo, hace otro"); self.assertNotEqual(p[2][1]["message_thread_id"], str(h))
        with ch.Lista() as l: l.de(K["uno"])["titulo"] = "Fotos nuevas"
        self.dice("x"); self.assertEqual([x[1].get("name") for x in self.pedido("editForumTopic")], ["tienda: Fotos nuevas"]); self.dice("y"); self.assertEqual(self.pedido("editForumTopic"), [])
        open(f"{self.d}/sin_red", "w").close(); r, s = self.dice("z"); self.assertEqual(r, 1); self.assertIn("No enviado: Telegram no contesta. Díselo aquí", s)

    def test_si_no_se_puede_encender_no_se_enciende(self):
        self.modo("no"); open(f"{self.d}/sin_red", "w").close(); self.assertRaises(OSError, tg.pon, ["todo"]); self.assertEqual(tg.modo(), "no")

    def test_lo_largo_va_en_varios(self):
        t = "\n".join(f"línea {i} con unas cuantas palabras" for i in range(400)); v = list(tg.trozos(t)); self.assertTrue(all(0 < len(x) <= 3500 for x in v)); self.assertEqual("\n".join(v), t)
        self.assertEqual([len(x) for x in tg.trozos("a" * 8000)], [3500, 3500, 1000]); self.assertEqual("".join(tg.trozos("palabra " * 900)).replace(" ", ""), "palabra" * 900); self.assertEqual(list(tg.trozos("")), [])

    def test_avisos(self):
        self.modo("avisa"); tg.avisa([f"{K['uno']}:libre"]); self.assertEqual(self.pedido(), [["sendMessage", dict(text="Revisa el ordenador: «tienda: Fotos de la web» ha terminado.")]])
        self.assertEqual(tg.nombre(dict(cwd="/p/tienda", titulo="arregla lo de Ana", frase=True)), "tienda", "si no es un título sino lo que escribiste, no sale del ordenador")
        tg.avisa([f"{K['uno']}:permiso", f"{K['dos']}:pregunta", "yano:libre"]); self.assertEqual(self.pedido()[0][1]["text"], "Revisa el ordenador:\n· «tienda: Fotos de la web» te pide un permiso\n· «juegos» te pregunta algo")
        x = time.localtime(time.time() + 3000); tg.avisa([f":{int(time.time()) + 3000}"]); self.assertRegex(self.pedido()[0][1]["text"], rf"^Revisa el ordenador: se ha acabado la cuota hasta las? {x.tm_hour}:{x.tm_min:02d}\.$")
        self.modo("todo"); tg.avisa([f"{K['dos']}:libre"]); p = self.pedido(); self.assertEqual([x[0] for x in p], ["createForumTopic", "sendMessage"]); self.assertIn("no te ha escrito aquí", p[1][1]["text"]); self.assertIn("message_thread_id", p[1][1])

    def test_quien_ha_parado(self):
        self.modo("avisa"); c = tg.Cartero(); sale = []; ap = lambda *a, **_: sale.append(a); e = lambda n, est, **k: dict(clave=K[n], cli="claude", est=est, espera="", **k); T = 1000.0
        c.mira([e("uno", "libre")], T, ap); c.mira([e("uno", "libre")], T + 60, ap); self.assertEqual(sale, [], "lo que ya estaba parado no es noticia")
        c.mira([e("uno", "trabaja")], T + 70, ap); c.mira([e("uno", "libre")], T + 80, ap); c.mira([e("uno", "trabaja")], T + 90, ap); c.mira([e("uno", "libre")], T + 100, ap); c.mira([e("uno", "libre")], T + 112, ap); self.assertEqual(sale, [], "un respiro entre dos pasos, tampoco")
        c.mira([e("uno", "libre")], T + 116, ap); self.assertEqual(sale, [("_avisa", f"{K['uno']}:libre")]); c.mira([e("uno", "libre")], T + 300, ap); self.assertEqual(len(sale), 1, "y una sola vez"); sale.clear()
        c.mira([e("uno", "trabaja"), e("dos", "trabaja")], T + 310, ap); c.mira([e("uno", "libre"), e("dos", "trabaja")], T + 320, ap); q = {**e("dos", "pregunta"), "espera": "permission prompt"}; c.mira([e("uno", "libre"), q], T + 330, ap); c.mira([e("uno", "libre"), q], T + 336, ap)
        self.assertEqual(sale, [("_avisa", f"{K['uno']}:libre", f"{K['dos']}:permiso")], "los que paran casi a la vez van juntos"); sale.clear()
        for t, est in ((400, "trabaja"), (410, None), (440, None)): c.mira([e("uno", est)], T + t, ap)
        self.assertEqual(sale, [], "si lo cierras tú, no hay que avisar")
        for n, t, h in (("uno", 500, 9000), ("dos", 550, 9030), ("uno", 600, 90000)): c.mira([e(n, "trabaja")], T + t, ap); [c.mira([e(n, "cuota", corte=(1, h, "five_hour"))], T + t + s, ap) for s in (5, 21)]
        self.assertEqual(sale, [("_avisa", ":9000"), ("_avisa", ":90000")], "la cuota se acaba para todos: un aviso por corte"); sale.clear()
        c.modo = "todo"; c.t_h = 9e9; c.mira([e("uno", "trabaja"), e("dos", "trabaja")], T + 700, ap)
        with tg.Memo() as m: m["dicho"] = {K["uno"]: T + 705, K["dos"]: T + 100}
        for s in (710, 726): c.mira([e("uno", "libre"), e("dos", "libre")], T + s, ap)
        self.assertEqual(sale, [("_avisa", f"{K['dos']}:libre")], "en conversación entera, solo de quien ha acabado sin escribirte"); c.modo = "no"
        for t, est in ((800, "trabaja"), (810, "libre"), (830, "libre")): c.mira([e("uno", est)], T + t, ap)
        self.assertEqual(len(sale), 1, "apagado, nada")

    def test_lo_que_escribes_llega_a_su_chat(self):
        self.modo("todo", 100); tg._entrega = lambda k, t: self.dado.append((k, t)) or ("está ocupadísimo" if "falla" in t else "sin cuota" if "seco" in t else "")
        with tg.Memo() as m: m["hilos"] = {K["uno"]: [11, "x"], K["dos"]: [22, "y"]}
        n = [0]
        def u(texto=None, hilo=11, chat=4242, tipo="private", hace=0, id_=None, **k): n[0] += 1; return dict(update_id=id_ or n[0], message=dict(message_id=500 + n[0], date=int(time.time()) - hace, chat=dict(id=chat, type=tipo), **(dict(message_thread_id=hilo) if hilo else {}), **(dict(text=texto) if texto else {}), **k))
        def llega(*us): sys.stdin = io.StringIO("4242\n" + json.dumps(dict(ok=True, result=us))); tg.llega(); sys.stdin = sys.__stdin__; d = self.dado[:]; self.dado.clear(); return d, self.pedido()
        d, p = llega(u("sí, adelante"), u("hola\nadiós\x1b[31m", 22)); self.assertEqual(d, [(K["uno"], "sí, adelante"), (K["dos"], "hola\nadiós[31m")]); self.assertEqual([(x[0], x[1]["message_id"]) for x in p], [("setMessageReaction", "501"), ("setMessageReaction", "502")])
        d, p = llega(u("repetido", id_=2), u("de otro", chat=666), u("de un grupo", tipo="group"), u("de antes de encenderlo", hace=900), u(forum_topic_edited={})); self.assertEqual((d, p), ([], []), "nada de esto cuenta")
        d, p = llega(u("a quién", None), u("a quién", 99)); self.assertEqual(d, []); self.assertTrue(all("dentro del hilo" in x[1]["text"] for x in p)); self.assertEqual([x[1].get("message_thread_id") for x in p], [None, "99"])
        d, p = llega(u(photo=[{}])); self.assertEqual(d, []); self.assertIn("solo le puedo pasar texto", p[0][1]["text"]); d, p = llega(u("falla"), u("seco")); self.assertEqual([x[1]["text"] for x in p], ["No le ha llegado: está ocupadísimo.", "Le ha llegado, pero los chats no tienen cuota ahora mismo."])
        tg._entrega = self.antes[0]; ch.vivos = lambda *_: []; self.assertIn("se puede escribir en el ordenador", tg._entrega(K["uno"], "/clear")); self.assertIn("ya no está abierto", tg._entrega(K["uno"], "hola"))
        self.modo("no"); d, p = llega(u("tarde")); self.assertEqual((d, p), ([], []), "apagado a mitad de camino")

    def test_escuchar(self):
        self.modo("no"); c = tg.Cartero(); sale = []; ap = lambda *a, entra=None: sale.append((a, entra and entra.read()))
        def oye(seg=8):
            fin = time.time() + seg
            while c.oreja() and time.time() < fin: c.oido(ap)
        c.escucha(time.time()); self.assertEqual(c.oreja(), []); self.modo("todo"); c.escucha(time.time()); self.assertEqual(len(c.oreja()), 1); p = c.oye
        with open(f"{self.d}/entra.n", "w") as f: json.dump([dict(update_id=7, message={})], f)
        os.rename(f"{self.d}/entra.n", f"{self.d}/entra.json"); oye(); self.assertEqual(sale[0][0], ("_llega",)); self.assertEqual(json.loads(sale[0][1].split(b"\n", 1)[1])["result"][0]["update_id"], 7); self.assertTrue(sale[0][1].startswith(b"4242\n"))
        c.escucha(time.time()); fin = time.time() + 8; desde = lambda: [json.loads(l)[1]["offset"] for l in open(f"{self.d}/pedido")]
        while len(desde()) < 2 and time.time() < fin: time.sleep(.05)
        self.assertEqual(desde(), ["0", "8"], "lo atendido no se vuelve a pedir"); p = c.oye; self.modo("no"); c.escucha(time.time()); self.assertEqual((c.oreja(), p.poll() is None), ([], False), "al apagarlo deja de escuchar")
        open(f"{self.d}/sin_red", "w").close(); self.modo("todo")
        for i in range(3): c.escucha(9e9); oye()
        self.assertEqual(c.mal, "no contesta"); self.assertGreater(c.luego, time.time() + 5); c.escucha(time.time()); self.assertEqual(c.oreja(), [], "sin red insiste cada vez menos"); os.remove(f"{self.d}/sin_red"); self.modo("no"); c.escucha(9e9); self.assertEqual(c.mal, "")


if __name__ == "__main__": unittest.main(verbosity=2, warnings="ignore")
