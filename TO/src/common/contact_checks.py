# src/common/contact_checks.py

import os
import json
from typing import Dict, Any

import aiohttp


class PhoneValidationError(Exception):
    pass


class EmailValidationError(Exception):
    pass


class PlateValidationError(Exception):
    pass


NUMVALIDATE_URL = "https://numvalidate.com/api/validate"
DISIFY_URL = "https://disify.com/api/email"
IMMAT_API_URL = "https://immat-api.fr/api/vehicles"


async def validate_phone_with_numvalidate(phone: str) -> Dict[str, Any]:
    """
    Valide un numéro via NumValidate.
    https://numvalidate.com/api/validate?number=...
    """
    if not phone:
        raise PhoneValidationError("Numéro vide")

    params = {"number": phone}

    async with aiohttp.ClientSession() as session:
        async with session.get(NUMVALIDATE_URL, params=params, timeout=5) as resp:
            text = await resp.text()
            if resp.status != 200:
                raise PhoneValidationError(
                    f"NumValidate status {resp.status}: {text[:200]}"
                )
            try:
                data = json.loads(text)
            except Exception as e:
                raise PhoneValidationError(f"NumValidate parse error: {e}")

    return data


async def check_email_with_disify(email: str) -> Dict[str, Any]:
    """
    Vérifie un e-mail via Disify (format, DNS, disposable).
    GET https://disify.com/api/email/<email>
    """
    if not email:
        raise EmailValidationError("Email vide")

    url = f"{DISIFY_URL}/{email}"

    async with aiohttp.ClientSession() as session:
        async with session.get(url, timeout=5) as resp:
            text = await resp.text()
            if resp.status != 200:
                raise EmailValidationError(
                    f"Disify status {resp.status}: {text[:200]}"
                )
            try:
                data = json.loads(text)
            except Exception as e:
                raise EmailValidationError(f"Disify parse error: {e}")

    return data


async def check_plate_with_immat_api(plate: str) -> Dict[str, Any]:
    """
    Vérifie une plaque FR via Immat API.
    Nécessite IMMAT_API_KEY dans l'environnement.
    """
    if not plate:
        raise PlateValidationError("Plaque vide")

    api_key = os.getenv("IMMAT_API_KEY")
    if not api_key:
        raise PlateValidationError("Missing IMMAT_API_KEY")

    # Normalisation simple : garder alphanumérique, uppercase
    normalized_plate = "".join(ch for ch in plate if ch.isalnum()).upper()

    headers = {"Authorization": f"Bearer {api_key}"}
    params = {"plate": normalized_plate}

    async with aiohttp.ClientSession() as session:
        async with session.get(IMMAT_API_URL, headers=headers, params=params, timeout=5) as resp:
            text = await resp.text()

            # 404 = plaque non trouvée -> on considère invalide
            if resp.status == 404:
                raise PlateValidationError("NOT_FOUND")

            if resp.status != 200:
                raise PlateValidationError(
                    f"Immat API status {resp.status}: {text[:200]}"
                )

            try:
                data = json.loads(text)
            except Exception as e:
                raise PlateValidationError(f"Immat API parse error: {e}")

    return data
