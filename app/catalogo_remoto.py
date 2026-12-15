"""catalogo_remoto.py — mantiene data/catalogo.db al día desde la rama 'datos' de GitHub.

Solo actúa si existe la variable de entorno PORTFOLIOQUANT_CATALOGO_URL
(la pone el Dockerfile). En local, sin esa variable, no hace nada.
"""
import os
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

URL = os.environ.get("PORTFOLIOQUANT_CATALOGO_URL")
HORA_PUBLICACION_UTC = (6, 15)    # a partir de esta hora se espera el catálogo del día
ESPERA_REINTENTO_SEG = 3600       # si hay catálogo local, reintenta como mucho cada hora
ESPERA_SIN_CATALOGO_SEG = 30      # si no hay ninguno, reintenta cada 30 s
ESPERA_COMPROBACION_SEG = 60      # no abre el archivo local en cada clic
TIMEOUT_SEG = (10, 60)            # conexión, lectura
TAMANO_MAXIMO = 100 * 1024 * 1024

_candado = threading.Lock()
_estado = {"ultimo_intento": 0.0, "ultima_comprobacion": 0.0, "error": None}


def _leer_meta(ruta: Path) -> dict:
    """Abre el .db y comprueba que es un catálogo válido. Lanza excepción si no lo es."""
    con = sqlite3.connect(str(ruta))
    try:
        if con.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("el archivo está dañado")
        meta = dict(con.execute("SELECT clave, valor FROM metadatos").fetchall())
        n_activos = con.execute("SELECT COUNT(*) FROM activos").fetchone()[0]
        n_precios = con.execute("SELECT COUNT(*) FROM precios").fetchone()[0]
    finally:
        con.close()
    for clave in ("fecha_actualizacion", "ultima_fecha_datos"):
        if clave not in meta:
            raise ValueError(f"falta '{clave}' en los metadatos")
    if n_activos == 0 or n_precios == 0:
        raise ValueError("el catálogo está vacío")
    return meta


def _meta_local(ruta: Path):
    try:
        return _leer_meta(ruta)
    except Exception:  # noqa: BLE001  (archivo ausente, dañado o incompleto)
        return None


def _fecha_esperada() -> str:
    """Fecha de actualización que debería tener el catálogo ahora mismo (AAAA-MM-DD)."""
    ahora = datetime.now(timezone.utc)
    umbral = ahora.replace(hour=HORA_PUBLICACION_UTC[0], minute=HORA_PUBLICACION_UTC[1],
                           second=0, microsecond=0)
    if ahora < umbral:
        umbral -= timedelta(days=1)
    return umbral.date().isoformat()


def _descargar(ruta: Path, meta_local) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_name(ruta.name + ".descarga")
    try:
        r = requests.get(f"{URL}?v={int(time.time())}", stream=True, timeout=TIMEOUT_SEG)
        r.raise_for_status()
        total = 0
        with open(tmp, "wb") as f:
            for trozo in r.iter_content(chunk_size=1 << 20):
                total += len(trozo)
                if total > TAMANO_MAXIMO:
                    raise ValueError("el archivo descargado es demasiado grande")
                f.write(trozo)
        meta_nueva = _leer_meta(tmp)  # si no es válido, lanza error y no se sustituye nada
        if meta_local and meta_nueva["fecha_actualizacion"] <= meta_local["fecha_actualizacion"]:
            return  # todavía no hay un catálogo más nuevo que el que ya tenemos
        os.replace(tmp, ruta)
    finally:
        tmp.unlink(missing_ok=True)


def actualizar_si_toca(ruta: Path, aplazar: bool = False) -> dict:
    """
    Descarga el catálogo si el local es anterior al de hoy. Devuelve {"error": texto o None}.
    aplazar=True: hay un cálculo en marcha; no se sustituye el archivo todavía.
    """
    if not URL:
        return {"error": None}
    with _candado:
        ahora = time.time()
        existe = ruta.exists()
        if existe and ahora - _estado["ultima_comprobacion"] < ESPERA_COMPROBACION_SEG:
            return {"error": _estado["error"]}
        _estado["ultima_comprobacion"] = ahora

        meta_local = _meta_local(ruta) if existe else None
        if meta_local and meta_local["fecha_actualizacion"] >= _fecha_esperada():
            _estado["error"] = None
            return {"error": None}
        if meta_local and aplazar:
            return {"error": _estado["error"]}
        espera = ESPERA_REINTENTO_SEG if meta_local else ESPERA_SIN_CATALOGO_SEG
        if ahora - _estado["ultimo_intento"] < espera:
            return {"error": _estado["error"]}

        _estado["ultimo_intento"] = ahora
        try:
            _descargar(ruta, meta_local)
            _estado["error"] = None
        except Exception as e:  # noqa: BLE001
            _estado["error"] = f"{type(e).__name__}: {e}"
        return {"error": _estado["error"]}