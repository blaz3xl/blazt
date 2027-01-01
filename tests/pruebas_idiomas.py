#!/usr/bin/python3
"""Que todo lo que se lee esté en español y en inglés, que el inglés quepa en el panel y que se elija bien el idioma."""
import ast, glob, os, re, shutil, subprocess, sys, tempfile, unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
from blaztlib import windows as w
T = w.posix(w.entorno()["LOCALAPPDATA"]) + "/blazt/pruebas"; os.makedirs(T, exist_ok=True)      # aparte de lo tuyo, y con un camino corto: ahí va un zócalo
LETRAS = re.compile(r"[áéíóúñÁÉÍÓÚÑ¿¡«»]")
PALABRAS = re.compile(r"\b(el|la|los|las|un|una|de|del|en|que|con|por|para|sin|se|su|lo|al|y|no hay|abrir|cerrar|volver|cuenta|cuota|memoria|prueba|pruebas|ordenador|libres|hasta|pulsa|elige|parar|pausar|seguir|nuevo|ayuda|orden|chats? sin)\b", re.I)
LIMPIO = {k: v for k, v in os.environ.items() if not k.startswith(("BLAZT", "LC_", "LANG"))}
espanol = lambda t: LETRAS.search(t) or PALABRAS.search(t)
propio = lambda t: re.sub(r"[Ee]spañol|\bes\|en\b|^[\"']en[\"']$", "", t)      # así se llama en los dos


def textos(f):
    """Cada texto de un archivo de Python: (línea, trozo del código, su pareja si va en L(), si es un mensaje que ocupa varias líneas)."""
    src = open(f, encoding="utf-8").read(); r = []; trozo = lambda n: ast.get_source_segment(src, n); es_texto = lambda n: isinstance(n, ast.JoinedStr) or isinstance(n, ast.Constant) and isinstance(n.value, str)
    def anda(n, largo=False):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body and isinstance(n.body[0], ast.Expr) and isinstance(getattr(n.body[0], "value", None), ast.Constant):
            return [anda(h) for h in ast.iter_child_nodes(n) if h is not n.body[0]]
        if isinstance(n, ast.Call):
            if getattr(n.func, "id", "") == "L" and len(n.args) == 2: return r.append((n.lineno, *map(trozo, n.args), largo))
            largo = largo or getattr(n.func, "attr", getattr(n.func, "id", "")) in ("di", "print", "exit")
        if isinstance(n, ast.Tuple) and len(n.elts) == 2 and all(map(es_texto, n.elts)) and " " in trozo(n.elts[0]): return r.append((n.lineno, *map(trozo, n.elts), largo))      # las dos versiones, para elegir luego
        if es_texto(n): return r.append((n.lineno, trozo(n), None, largo))
        for h in ast.iter_child_nodes(n): anda(h, largo)
    anda(ast.parse(src)); return r


class Idiomas(unittest.TestCase):
    maxDiff = None

    def test_no_queda_nada_sin_traducir(self):
        mal, n = [], 0
        for f in sorted(glob.glob(f"{RAIZ}/blaztlib/*.py")):
            for l, a, b, _ in textos(f):
                q = f"{os.path.basename(f)}:{l}: "; ver = re.sub(r"\{[^{}]*\}", "", a)
                if b is None:
                    ver = propio(ver); codigo = re.fullmatch(r"[fr]*[\"'][\w ,:%/.\-]*[\"']", ver) and not LETRAS.search(ver) and len(ver.strip("fr\"'").split()) < 3          # «sin sitio», «para»: palabras con las que se entienden los programas
                    orden = "|" in a and not re.search(r"\w \w", a) or re.match(r"r[\"']|[fr]*[\"']bind ", a) or "bind -T" in a or "/dev/null" in a or ">>> blazt:" in a                                 # expresiones, órdenes y la marca de los archivos
                    if not codigo and not orden and espanol(ver): mal.append(q + a[:90])
                else:
                    n += 1
                    if espanol(propio(re.sub(r"\{[^{}]*\}", "", b))): mal.append(q + "en inglés pone " + b[:90])
        self.assertEqual(mal, []); self.assertGreater(n, 250)

    def test_cabe_en_el_panel(self):
        """Lo que en español va en una línea, en inglés también. Los mensajes sí pueden ocupar varias."""
        ancho = lambda t: max(len(x) for x in re.sub(r"\{[^{}]*\}", "0000", t).strip("fr\"'").replace("\\n", "\n").split("\n")); mal = []
        for f, tope in (("panel", 34), ("telegram", 32)):
            for l, a, b, largo in textos(f"{RAIZ}/blaztlib/{f}.py"):
                if b and not largo and ancho(a) <= tope < ancho(b) and "{e}" not in b and (f == "panel" or l < 20): mal.append(f"{f}.py:{l}: {ancho(b)} columnas: {b[:80]}")
        for t in textos(f"{RAIZ}/blaztlib/panel.py"):
            if "F12" in t[1] and "\n" in t[1]: mal += [x for x in (t[1] + "\n" + t[2]).replace('"""', "").split("\n") if len(x) > 34]
        self.assertEqual(mal, [])

    def test_cual_se_usa(self):
        d = tempfile.mkdtemp(prefix="blazt-idi-", dir=T); self.addCleanup(shutil.rmtree, d, True); os.makedirs(f"{d}/estado"); os.makedirs(f"{d}/run"); f = f"{d}/estado/idioma"
        b = lambda *a: subprocess.run([f"{RAIZ}/blazt", *a], env={**LIMPIO, "BLAZT_CASA": d, "HOME": d, "BLAZT_STATE": f"{d}/estado", "BLAZT_RUN": f"{d}/run", "BLAZT_TMUX": "blazt-prueba-idi"}, capture_output=True, text=True)
        def usa(**k): p = b("estado").stdout; self.assertTrue(p.startswith(("El guardián", "The guardian")), p); return "en" if "is not running" in p else "es"
        self.assertEqual(usa(), w.idioma(), "sin elegir nada, el de Windows")
        r = b("idioma"); self.assertEqual(r.returncode, 0); self.assertIn("blazt idioma en", r.stdout); self.assertEqual(b("idioma", "klingon").returncode, 2); self.assertFalse(os.path.exists(f))
        self.assertEqual(b("idioma", "en").stdout, "Language: English\n"); self.assertEqual(open(f).read(), "en\n"); self.assertEqual(usa(LANG="es_ES.UTF-8"), "en", "lo elegido manda sobre el sistema"); self.assertIn("blazt language es", b("language").stdout)
        ayuda = b("help").stdout; self.assertIn("opens the terminal", ayuda); self.assertEqual([x for x in ayuda.split("\n") if espanol(propio(x))], []); self.assertEqual(b("language", "Español").stdout, "Idioma: español\n"); self.assertEqual(usa(LANG="en_US.UTF-8"), "es")


if __name__ == "__main__": unittest.main(verbosity=2, warnings="ignore")
