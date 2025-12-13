"""Service SynthID pour la détection de documents générés par IA.

Implémente un provider "mock" (pour tests) et un squelette pour un provider
externe (ex: nano banana pro).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

logger = logging.getLogger(__name__)


@dataclass
class SynthIDResult:
    """Résultat agrégé pour une ou plusieurs images."""

    flag: bool
    score: float
    model: Optional[str] = None
    provider: Optional[str] = None
    details: Optional[Dict[str, Any]] = None

    def to_external_signals(self) -> Dict[str, Any]:
        return {
            "synthid_supported": True,
            "synthid_flag": bool(self.flag),
            "synthid_score": float(self.score),
            "synthid_model": self.model,
            "synthid_provider": self.provider,
        }


class MockSynthIDProvider:
    """Provider de test : ne fait aucune vraie analyse d'image."""

    def __init__(self, flag_all: bool = False, default_score: float = 0.0):
        self.flag_all = flag_all
        self.default_score = default_score

    def analyze_files(self, paths: List[Path]) -> SynthIDResult:
        # Si flag_all=True, on considère tout comme généré par IA, sinon jamais.
        flag = self.flag_all
        score = self.default_score
        return SynthIDResult(
            flag=flag,
            score=score,
            model="mock",
            provider="mock",
            details={
                "nb_files": len(paths),
                "flag_all": self.flag_all,
            },
        )


class SynthIDService:
    """Service de haut niveau chargé d'orchestrer les providers SynthID."""

    def __init__(self, config_path: str = "config/synthid_config.yaml"):
        self.config_path = config_path
        self._config = self._load_config(config_path)
        self._enabled = bool(self._config.get("synthid", {}).get("enabled", False))
        synth_cfg = self._config.get("synthid", {})
        self._provider_name = synth_cfg.get("provider", "mock")
        self._min_score_flag = float(synth_cfg.get("min_score_flag", 0.8))

        self._provider = self._build_provider(synth_cfg)
        logger.info(
            "SynthIDService initialisé (enabled=%s, provider=%s)",
            self._enabled,
            self._provider_name,
        )

    # ---------------- Config & provider ----------------

    def _load_config(self, path: str) -> Dict[str, Any]:
        try:
            p = Path(path)
            if not p.exists():
                logger.warning("Config SynthID '%s' introuvable, désactivation", path)
                return {}
            with p.open("r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
        except Exception as e:
            logger.error("Erreur lecture config SynthID '%s': %s", path, e)
            return {}

    def _build_provider(self, synth_cfg: Dict[str, Any]):
        provider = synth_cfg.get("provider", "mock")

        if provider == "mock":
            mock_cfg = synth_cfg.get("mock", {}) or {}
            flag_all = bool(mock_cfg.get("flag_all", False))
            default_score = float(mock_cfg.get("default_score", 0.0))
            return MockSynthIDProvider(flag_all=flag_all, default_score=default_score)

        # Placeholder pour un provider externe type nano banana
        # Pour l'instant, on retombe sur le mock mais on log l'intention.
        logger.warning(
            "Provider SynthID '%s' non implémenté, fallback sur mock.", provider
        )
        mock_cfg = synth_cfg.get("mock", {}) or {}
        return MockSynthIDProvider(
            flag_all=bool(mock_cfg.get("flag_all", False)),
            default_score=float(mock_cfg.get("default_score", 0.0)),
        )

    # ---------------- API publique ----------------

    def is_enabled(self) -> bool:
        return self._enabled and self._provider is not None

    def analyze_images(self, file_paths: List[str]) -> SynthIDResult:
        """Analyse une liste de chemins d'images ou de PDF convertis."""
        if not self.is_enabled():
            logger.info("SynthIDService désactivé, retourne un résultat neutre.")
            return SynthIDResult(
                flag=False,
                score=0.0,
                model=None,
                provider=self._provider_name,
                details={"enabled": False},
            )

        paths = [Path(p) for p in file_paths if p]
        if not paths:
            return SynthIDResult(
                flag=False,
                score=0.0,
                model=None,
                provider=self._provider_name,
                details={"empty": True},
            )

        # Délégué au provider concret (mock ou autre)
        result = self._provider.analyze_files(paths)
        # Appliquer min_score_flag si besoin
        if result.score < self._min_score_flag:
            # en dessous du seuil -> on ne flag pas
            return SynthIDResult(
                flag=False,
                score=result.score,
                model=result.model,
                provider=result.provider,
                details=result.details,
            )
        return result
