import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ConfigCartera:
    divisa_base: str
    ruta_tickers: str
    años_historico_descarga: int
    años_ventana_covarianza: int
    bl_ventana_momentum_meses: int = 12
    bl_lambda_amortiguacion: float = 0.5
    bl_tau: float = 0.05
    bl_delta_aversion_riesgo: float = 2.5
    fracciones_rango: dict = field(
        default_factory=lambda: {"conservador": 0.25, "moderado": 0.50, "agresivo": 0.75}
    )
    bt_estimador: str = "shrinkage"
    bt_anios_entrenamiento: int = 3
    bt_meses_rebalanceo: int = 3
    bt_costo_transaccion_bps: float = 0.0
    bt_ventanas_sensibilidad: list = field(default_factory=lambda: [2, 3, 5])

    def __post_init__(self):
        divisas_validas = {"EUR", "USD"}
        if self.divisa_base not in divisas_validas:
            raise ValueError(f"Divisa base no soportada: {self.divisa_base}")
        if not Path(self.ruta_tickers).exists():
            raise FileNotFoundError(
                f"No se encontró el archivo de tickers: {self.ruta_tickers}"
            )
        if self.años_historico_descarga <= 0:
            raise ValueError("años_historico_descarga debe ser positivo")
        if self.años_ventana_covarianza <= 0:
            raise ValueError("años_ventana_covarianza debe ser positivo")
        if self.años_ventana_covarianza > self.años_historico_descarga:
            raise ValueError(
                "años_ventana_covarianza no puede ser mayor que años_historico_descarga"
            )
        if self.bl_ventana_momentum_meses <= 0:
            raise ValueError("bl_ventana_momentum_meses debe ser positivo")
        if not 0 < self.bl_lambda_amortiguacion <= 1:
            raise ValueError("bl_lambda_amortiguacion debe estar entre 0 y 1")
        if self.bl_tau <= 0:
            raise ValueError("bl_tau debe ser positivo")
        if self.bl_delta_aversion_riesgo <= 0:
            raise ValueError("bl_delta_aversion_riesgo debe ser positivo")
        perfiles = {"conservador", "moderado", "agresivo"}
        if set(self.fracciones_rango) != perfiles:
            raise ValueError(
                "fracciones_rango debe incluir exactamente: conservador, moderado, agresivo"
            )
        for perfil, fraccion in self.fracciones_rango.items():
            if not 0 <= fraccion <= 1:
                raise ValueError(f"fracciones_rango[{perfil}] debe estar entre 0 y 1")
        estimadores_validos = {"historico", "shrinkage", "black_litterman"}
        if self.bt_estimador not in estimadores_validos:
            raise ValueError(f"bt_estimador debe ser uno de: {sorted(estimadores_validos)}")
        if self.bt_anios_entrenamiento <= 0:
            raise ValueError("bt_anios_entrenamiento debe ser positivo")
        if self.bt_meses_rebalanceo <= 0:
            raise ValueError("bt_meses_rebalanceo debe ser positivo")
        if self.bt_costo_transaccion_bps < 0:
            raise ValueError("bt_costo_transaccion_bps no puede ser negativo")
        if not self.bt_ventanas_sensibilidad or any(v <= 0 for v in self.bt_ventanas_sensibilidad):
            raise ValueError("bt_ventanas_sensibilidad debe tener años positivos")
        if max(self.bt_ventanas_sensibilidad + [self.bt_anios_entrenamiento]) >= self.años_historico_descarga:
            raise ValueError(
                "Las ventanas de entrenamiento deben ser menores que años_historico_descarga"
            )

    @classmethod
    def desde_json(cls, ruta_config: str = "config.json") -> "ConfigCartera":
        ruta = Path(ruta_config)
        if not ruta.exists():
            raise FileNotFoundError(
                f"No se encontró el archivo de configuración: {ruta_config}"
            )
        with open(ruta, "r", encoding="utf-8") as f:
            datos = json.load(f)
        return cls(**datos)