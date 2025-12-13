"""Utilitaires de validation SIRET.

Combine:
- une validation locale (normalisation + longueur + algorithme de Luhn)
- une validation distante via l'API Sirene (entreprise.data.gouv.fr)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Dict, Optional

import httpx

logger = logging.getLogger(__name__)


class SiretValidationError(Exception):
    """Erreur levée lorsque le SIRET est invalide ou inconnu."""


@dataclass
class SiretApiInfo:
    """Informations principales renvoyées par l'API Sirene pour un SIRET."""

    siret: str
    siren: Optional[str] = None
    denomination: Optional[str] = None
    activite_principale: Optional[str] = None
    etat_administratif: Optional[str] = None
    raw: Optional[Dict[str, Any]] = None


def normalize_siret(value: str) -> str:
    """Normalise une chaîne SIRET en ne gardant que les chiffres."""
    if value is None:
        return ""
    return "".join(ch for ch in str(value) if ch.isdigit())


def _luhn_check(number: str) -> bool:
    """Applique l'algorithme de Luhn sur une chaîne de chiffres."""
    total = 0
    reverse = number[::-1]
    for i, ch in enumerate(reverse):
        d = int(ch)
        # On double un chiffre sur deux en partant de la droite (index 1, 3, 5, ...)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def fetch_siret_info_from_api(siret: str, timeout: float = 5.0) -> SiretApiInfo:
    """Interroge l'API Sirene open data pour récupérer les infos d'un SIRET.

    API:
        https://entreprise.data.gouv.fr/api/sirene/v3/etablissements/{siret}

    Raises:
        SiretValidationError: si le SIRET est inconnu ou si l'API retourne une erreur fonctionnelle.
    """
    base_url = "https://entreprise.data.gouv.fr/api/sirene/v3/etablissements"
    url = f"{base_url}/{siret}"

    try:
        resp = httpx.get(url, timeout=timeout)
    except Exception as e:  # robustesse réseau
        logger.warning("Erreur réseau lors de l'appel API Sirene pour %s: %s", siret, e)
        raise SiretValidationError(f"Impossible de contacter l'API Sirene pour le SIRET {siret}") from e

    if resp.status_code == 404:
        raise SiretValidationError(f"SIRET {siret} inconnu dans la base Sirene")
    if resp.status_code >= 400:
        logger.warning(
            "Erreur HTTP %s lors de l'appel API Sirene pour %s: %s",
            resp.status_code,
            siret,
            resp.text,
        )
        raise SiretValidationError(
            f"Erreur de l'API Sirene (status={resp.status_code}) pour le SIRET {siret}"
        )

    data = resp.json()
    etab = data.get("etablissement") or {}
    unite_legale = etab.get("unite_legale") or {}

    siren = etab.get("siren") or unite_legale.get("siren")
    denomination = (
        unite_legale.get("denomination")
        or unite_legale.get("denomination_usuelle_1")
        or unite_legale.get("nom")  # personnes physiques
    )
    activite_principale = (
        etab.get("activite_principale") or unite_legale.get("activite_principale")
    )
    etat_administratif = (
        etab.get("etat_administratif") or unite_legale.get("etat_administratif_unite_legale")
    )

    return SiretApiInfo(
        siret=siret,
        siren=siren,
        denomination=denomination,
        activite_principale=activite_principale,
        etat_administratif=etat_administratif,
        raw=data,
    )


def validate_siret(value: str, use_remote: bool = True) -> str:
    """Valide un SIRET et, par défaut, vérifie aussi son existence via l'API Sirene.

    Étapes :
        - normalisation
        - longueur / digits
        - contrôle Luhn
        - appel API Sirene (optionnel mais activé par défaut)

    Args:
        value: SIRET brut (avec ou sans espaces)
        use_remote: si True, interroge aussi l'API Sirene pour vérifier l'existence.

    Returns:
        Le SIRET normalisé (14 chiffres).

    Raises:
        SiretValidationError: si le SIRET est invalide ou inconnu.
    """
    siret = normalize_siret(value)

    if len(siret) != 14:
        raise SiretValidationError(
            f"SIRET doit contenir 14 chiffres (reçu: '{siret}')"
        )
    if not siret.isdigit():
        raise SiretValidationError("SIRET ne doit contenir que des chiffres")
    if not _luhn_check(siret):
        raise SiretValidationError("SIRET invalide (échec du contrôle de clé)")

    if use_remote:
        _ = fetch_siret_info_from_api(siret)

    return siret
