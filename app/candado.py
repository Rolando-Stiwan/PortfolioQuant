"""candado.py — candado global en archivo: solo un cálculo a la vez."""
import json
import os
import time
from pathlib import Path

CADUCIDAD_SEG = 360  # si el candado tiene más de 6 min, se considera roto y se libera


def adquirir(ruta: Path, id_calculo: str) -> bool:
    """Crea el candado de forma atómica. True si lo consigues, False si está ocupado."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            fd = os.open(ruta, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                edad = time.time() - ruta.stat().st_mtime
            except FileNotFoundError:
                continue  # se liberó justo ahora: reintenta
            if edad < CADUCIDAD_SEG:
                return False
            try:
                ruta.unlink()  # candado caducado
            except FileNotFoundError:
                pass
            except OSError:
                return False
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"id": id_calculo, "inicio": time.time()}, f)
        return True
    return False


def liberar(ruta: Path, id_calculo: str) -> None:
    """Libera el candado solo si es de este cálculo."""
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        if datos.get("id") == id_calculo:
            ruta.unlink()
    except (OSError, ValueError):
        pass