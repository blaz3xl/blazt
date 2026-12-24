CFLAGS ?= -std=gnu17 -O2 -Wall -Wextra -Wno-format-truncation -D_FORTIFY_SOURCE=2 -fstack-protector-strong
INTEGRA = $(notdir $(wildcard integra/*))
PY = $(wildcard blaztlib/*.py)

all: build/blaztd build/blazt-sh build/blazt-rescate build/blazt build/.py $(addprefix build/,$(INTEGRA)) $(if $(wildcard vendor/tmux),build/tmux)

build/%: src/%.c src/comun.h src/clasifica.h
	@mkdir -p build
	$(CC) $(CFLAGS) -static -s -o $@ $<
build/blazt: blazt
	@mkdir -p build
	install -m 755 $< $@
build/.py: $(PY)
	@rm -rf build/blaztlib && mkdir -p build/blaztlib
	install -m 644 $(PY) build/blaztlib/ && touch $@
$(addprefix build/,$(INTEGRA)): build/%: integra/%
	install -m $(if $(filter %.sh,$<),755,644) $< $@
# Si hay un tmux propio en vendor/tmux, blazt lleva ese; si no, usa el del sistema.
build/tmux:
	@mkdir -p build
	cp -a vendor/tmux build/tmux

test: all
	python3 -B tests/pruebas.py
	python3 -B tests/pruebas_instalar.py
	python3 -B tests/pruebas_chats.py
	python3 -B tests/pruebas_cuota.py
	python3 -B tests/pruebas_telegram.py
	python3 -B tests/pruebas_idiomas.py
	python3 -B tests/pruebas_sistema.py
	python3 -B tests/pruebas_terminal.py
instalar install: all
	build/blazt instalar
clean:
	rm -rf build

.PHONY: all test instalar install clean
