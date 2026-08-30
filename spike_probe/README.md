# Spike probe · Fase 0

Probe tecnico aislado del paquete EIR Desktop v1. Valida la unica
hipotesis arriesgada del plan ANTES de invertir en core_desktop/ ni en
los 4 runners de rol.

## Que valida

1. `numpy-stl` compila e importa bajo Python en Windows.
2. `stl.mesh.Mesh` genera y escribe un cubo 1mm^3 a disco.
3. `Flask` levanta en 127.0.0.1:5175.
4. `pywebview` abre una ventana nativa apuntando a ese Flask.

## Que NO valida

- No toca `core/` del proyecto principal (cero dependencias EIR).
- No valida el loop agentico (Fase 1 real).
- No construye el bundle PyInstaller (solo se escribe `build_desktop.spec`,
  no se ejecuta - decision del Soberano).

## Uso

```powershell
py -m pip install -r eir_desktop_v1/requirements_probe.txt
py eir_desktop_v1/spike_probe/probe_pyinstaller.py
```

Se abrira una ventana nativa. Cierrala para cerrar el probe.

## Resultado esperado

Terminal imprime:

```
[1/3] numpy-stl...       OK - cubo 1mm^3 escrito (NNN bytes), recargado OK
[2/3] Flask 127.0.0.1:5175...  OK - Flask app construida
[3/3] pywebview ventana nativa...  OK - ventana abierta y cerrada sin error

Probe completo en X.XXs.
Luz verde para PASADA 2 (4 runners + frontend + docs).
```

Si `numpy-stl` falla el import, la Fase 0 aborta y conviene conversar
la migracion a Tauri/OpenWork (Fase 5 documentada en `../docs/09`).

## Artefactos

- `probe_pyinstaller.py` - script del probe
- `probe_data.stl` - STL generado al correr el probe (gitignored)
