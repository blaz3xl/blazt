"""Hablar con el servidor de tmux sin lanzar tmux. En Windows abrir un programa cuesta unos 100 ms, y el panel le pregunta varias veces por segundo:
por su zócalo son un par de milisegundos. Es lo mismo que hace el programa «tmux»; si algo no encaja, quien llama lo lanza como siempre."""
import os, socket, struct

VERSION, UTF8 = 8, 0x10000
FLAGS, CWD, TERM, FEATURES, TTY, PID, ENTORNO, LISTO = 111, 108, 101, 109, 102, 107, 105, 106          # presentarse
ORDEN, SALE, SALGO, SE_VA = 200, 203, 205, 204
LEE, LEIDO, FIN_LEIDO, ABRE, ESCRIBE, PUEDES = 300, 301, 302, 303, 304, 305


def ruta(nombre): return f"{os.environ.get('TMUX_TMPDIR') or '/tmp'}/tmux-{os.getuid()}/{nombre}"


def tmux(nombre, args, entra=b"", espera=15):
    """(código, lo que dice, los errores). OSError si no hay con quién hablar o contesta algo que no se entiende."""
    s = socket.socket(socket.AF_UNIX); s.settimeout(espera); dado = False
    try:
        s.connect(ruta(nombre)); yo = os.getpid(); m = lambda t, d=b"": struct.pack("<IIII", t, 16 + len(d), VERSION, yo) + d; z = lambda x: x.encode(errors="surrogateescape") + b"\0"
        orden = struct.pack("<i", len(args)) + b"".join(z(str(x)) for x in args)
        if len(orden) > 16000: raise OSError("muy larga")
        s.sendall(m(FLAGS, struct.pack("<Q", UTF8)) + m(TERM, b"\0") + m(FEATURES, struct.pack("<i", 0)) + m(TTY, b"\0") + m(CWD, z(os.getcwd())) + m(PID, struct.pack("<i", yo)) +
                  b"".join(m(ENTORNO, z(f"{k}={os.environ[k]}")) for k in ("TMUX", "TMUX_PANE") if k in os.environ) + m(LISTO) + m(ORDEN, orden))
        b, sal = b"", {1: b"", 2: b""}; de = {}
        while True:
            while len(b) < 16 or len(b) < (n := struct.unpack_from("<I", b, 4)[0] & 0xffff):
                x = s.recv(65536)
                if not x: raise (Dado if dado else OSError)("tmux ha colgado")
                b += x
            t, d, b = struct.unpack_from("<I", b)[0], b[16:n], b[n:]; dado = True
            if t == ABRE: st, fd = struct.unpack_from("<ii", d); de[st] = fd; s.sendall(m(PUEDES, struct.pack("<ii", st, 0)))
            elif t == LEE:                                                     # los archivos los abre quien pregunta, no el servidor
                st, fd = struct.unpack_from("<ii", d); mal = 0; dentro = entra
                if fd < 0:
                    try:
                        with open(d[8:].rstrip(b"\0"), "rb") as f: dentro = f.read()
                    except OSError as e: dentro, mal = b"", e.errno
                for i in range(0, len(dentro), 8000): s.sendall(m(LEIDO, struct.pack("<i", st) + dentro[i:i + 8000]))
                s.sendall(m(FIN_LEIDO, struct.pack("<ii", st, mal)))
            elif t == ESCRIBE: st, = struct.unpack_from("<i", d); fd = de.get(st, st); sal[fd] = sal.get(fd, b"") + d[4:]
            elif t in (SALE, SE_VA):
                try: s.sendall(m(SALGO))
                except OSError: pass
                return struct.unpack_from("<i", d)[0] if len(d) >= 4 else 0, sal[1].decode(errors="replace"), sal[2].decode(errors="replace")
    except TimeoutError: raise Dado("tmux no contesta") from None                    # la orden ya le ha llegado: repetirla podría hacerla dos veces
    finally: s.close()


class Dado(RuntimeError): pass
