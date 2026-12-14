"""ejecutor.py — lanza scripts/run_app.py en segundo plano con tiempo máximo."""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import candado

RAIZ = Path(__file__).resolve().parent.parent
CARPETA_RUNS = RAIZ / "resultados" / "app_runs"
RUTA_CANDADO = CARPETA_RUNS / "candado.lock"
SCRIPT = RAIZ / "scripts" / "run_app.py"
LIMITE_SEG = 300          # tiempo máximo del cálculo (5 min)
BORRAR_TRAS_SEG = 3600    # los resultados antiguos se borran a la hora
_ID_VALIDO = re.compile(r"[0-9a-f]{12}")


def _escribir_estado(carpeta: Path, estado: dict) -> None:
    tmp = carpeta / "estado.tmp"
    tmp.write_text(json.dumps(estado, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, carpeta / "estado.json")


def _limpiar_viejos() -> None:
    if not CARPETA_RUNS.exists():
        return
    for d in CARPETA_RUNS.iterdir():
        if d.is_dir() and time.time() - d.stat().st_mtime > BORRAR_TRAS_SEG:
            shutil.rmtree(d, ignore_errors=True)


def _trabajo(id_calculo: str, carpeta: Path, fecha_inicio: str, inicio: float) -> None:
    salida = carpeta / "salida"
    cmd = [
        sys.executable, str(SCRIPT),
        "--config", str(carpeta / "config.json"),
        "--tickers", str(carpeta / "tickers.txt"),
        "--fecha-inicio", fecha_inicio,
        "--salida", str(salida),
    ]
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    try:
        r = subprocess.run(
            cmd, cwd=RAIZ, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=LIMITE_SEG, env=env,
        )
        if r.returncode == 0 and (salida / "ranking_metodos.csv").exists():
            estado = {"estado": "ok", "mensaje": ""}
        else:
            lineas = [l for l in r.stderr.splitlines() if l.strip()]
            msg = lineas[-1] if lineas else f"El cálculo terminó con código {r.returncode}."
            estado = {"estado": "error", "mensaje": msg}
    except subprocess.TimeoutExpired:
        estado = {"estado": "tiempo",
                  "mensaje": f"El cálculo superó el máximo de {LIMITE_SEG // 60} minutos y se canceló."}
    except Exception as e:  # noqa: BLE001
        estado = {"estado": "error", "mensaje": f"{type(e).__name__}: {e}"}
    finally:
        candado.liberar(RUTA_CANDADO, id_calculo)
    _escribir_estado(carpeta, {**estado, "inicio": inicio, "fin": time.time()})


def lanzar(config: dict, tickers: list, fecha_inicio: str):
    """
    config: parámetros para config.json. tickers: lista de (ticker, clase).
    Devuelve el id del cálculo, o None si la app está ocupada.
    """
    CARPETA_RUNS.mkdir(parents=True, exist_ok=True)
    _limpiar_viejos()
    id_calculo = uuid.uuid4().hex[:12]
    if not candado.adquirir(RUTA_CANDADO, id_calculo):
        return None
    try:
        carpeta = CARPETA_RUNS / id_calculo
        carpeta.mkdir(parents=True)
        (carpeta / "config.json").write_text(
            json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
        (carpeta / "tickers.txt").write_text(
            "\n".join(f"{t},{c}" for t, c in tickers) + "\n", encoding="utf-8")
        inicio = time.time()
        _escribir_estado(carpeta, {"estado": "corriendo", "mensaje": "", "inicio": inicio})
        threading.Thread(
            target=_trabajo, args=(id_calculo, carpeta, fecha_inicio, inicio), daemon=True
        ).start()
    except Exception:
        candado.liberar(RUTA_CANDADO, id_calculo)
        raise
    return id_calculo


def leer_estado(id_calculo):
    """Estado del cálculo, o None si no existe."""
    if not id_calculo or not _ID_VALIDO.fullmatch(id_calculo):
        return None
    carpeta = CARPETA_RUNS / id_calculo
    estado = None
    for _ in range(3):  # reintento por si justo se está reescribiendo
        try:
            estado = json.loads((carpeta / "estado.json").read_text(encoding="utf-8"))
            break
        except (OSError, ValueError):
            time.sleep(0.2)
    if estado is None:
        return None
    if estado["estado"] == "corriendo" and time.time() - estado["inicio"] > candado.CADUCIDAD_SEG:
        estado = {**estado, "estado": "error",
                  "mensaje": "El cálculo se interrumpió (la app se reinició). Vuelve a lanzarlo."}
    estado["carpeta"] = str(carpeta / "salida")
    return estado