# src/common/contact_checks.py
"""Vérifications externes (téléphone / email / immatriculation).

Objectifs:
- Fournir des fonctions stables importées par app/main.py (routes historiques).
- Éviter les 404/URLs obsolètes : NumValidate a changé/renvoie 404 -> remplacement par Numverify (API Layer).

Variables d'environnement attendues:
- NUMVERIFY_API_KEY : clé Numverify (https://numverify.com)
- IMMAT_API_KEY : clé immat-api.fr (si utilisé)
"""

import os
import json
from typing import Dict, Any, Optional

import aiohttp


class PhoneValidationError(Exception):
    pass


class EmailValidationError(Exception):
    pass


class PlateValidationError(Exception):
    pass


# --- PHONE (Numverify) ---
# Doc: Numverify endpoint /validate?access_key=...&number=... (&country_code=&format=1)
NUMVERIFY_URL = "http://apilayer.net/api/validate"

# --- EMAIL (Disify) ---
DISIFY_URL = "https://disify.com/api/email"

# --- PLATE (immat-api.fr) ---
IMMAT_API_URL = "https://immat-api.fr/api/vehicles"


async def validate_phone_with_numvalidate(phone: str) -> Dict[str, Any]:
    """Compat: conserve l'ancien nom de fonction.

    Avant: NumValidate.
    Maintenant: Numverify (Numvalidate renvoie 404 dans ton environnement).

    Retour attendu (min):
    - valid: bool
    - countryCode: str | None
    """
    if not phone:
        raise PhoneValidationError("Numéro vide")

    api_key = os.getenv("NUMVERIFY_API_KEY")
    if not api_key:
        raise PhoneValidationError("Missing NUMVERIFY_API_KEY (Numverify)")

    params = {
        "access_key": api_key,
        "number": str(phone),
        # country_code facultatif (si tu veux forcer 'FR' par ex.)
        # "country_code": "FR",
        "format": 1,
    }

    async with aiohttp.ClientSession() as session:
        async with session.get(NUMVERIFY_URL, params=params, timeout=8) as resp:
            text = await resp.text()
            if resp.status != 200:
                raise PhoneValidationError(
                    f"Numverify status {resp.status}: {text[:200]}"
                )
            try:
                data = json.loads(text)
            except Exception as e:
                raise PhoneValidationError(f"Numverify parse error: {e}")

    # Numverify renvoie parfois {"success":false,"error":{...}}
    if isinstance(data, dict) and data.get("success") is False:
        err = data.get("error", {})
        raise PhoneValidationError(
            f"Numverify error: {err.get('type') or err.get('code')}: {err.get('info')}"
        )

    # Normaliser pour que main.py reste compatible
    return {
        "valid": bool(data.get("valid")) if isinstance(data, dict) else False,
        "countryCode": (data.get("country_code") if isinstance(data, dict) else None),
        "raw": data,
    }


async def check_email_with_disify(email: str) -> Dict[str, Any]:
    """Vérifie un e-mail via Disify (format, DNS, disposable).
    GET https://disify.com/api/email/<email>
    """
    if not email:
        raise EmailValidationError("Email vide")

    url = f"{DISIFY_URL}/{email}"

    async with aiohttp.ClientSession() as session:
        async with session.get(url, timeout=8) as resp:
            text = await resp.text()
            if resp.status != 200:
                raise EmailValidationError(f"Disify status {resp.status}: {text[:200]}")
            try:
                data = json.loads(text)
            except Exception as e:
                raise EmailValidationError(f"Disify parse error: {e}")

    return data


async def check_plate_with_immat_api(plate: str) -> Dict[str, Any]:
    """Vérifie une plaque FR via Immat API.
    Nécessite IMMAT_API_KEY dans l'environnement.
    """
    if not plate:
        raise PlateValidationError("Plaque vide")

    api_key = os.getenv("IMMAT_API_KEY")
    if not api_key:
        raise PlateValidationError("Missing IMMAT_API_KEY")

    normalized_plate = "".join(ch for ch in str(plate) if ch.isalnum()).upper()

    headers = {"Authorization": f"Bearer {api_key}"}
    params = {"plate": normalized_plate}

    async with aiohttp.ClientSession() as session:
        async with session.get(IMMAT_API_URL, headers=headers, params=params, timeout=10) as resp:
            text = await resp.text()

            if resp.status == 404:
                raise PlateValidationError("NOT_FOUND")

            if resp.status != 200:
                raise PlateValidationError(f"Immat API status {resp.status}: {text[:200]}")

            try:
                data = json.loads(text)
            except Exception as e:
                raise PlateValidationError(f"Immat API parse error: {e}")

    return data
