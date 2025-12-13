# src/common/iban.py

import aiohttp
import logging

logger = logging.getLogger(__name__)


class IbanValidationError(Exception):
    """Erreur lors de la validation d'un IBAN."""
    pass


async def validate_iban_with_openiban(iban: str) -> dict:
    """
    Validation IBAN via OpenIBAN API.
    Retourne un dict normalisé :

        {
            "valid": True/False,
            "country": "FR",
            "bank_name": "BNP Paribas"
        }
    """

    if not iban:
        raise IbanValidationError("IBAN vide")

    url = f"https://openiban.com/validate/{iban}?getBIC=true"

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=10) as resp:
                if resp.status != 200:
                    raise IbanValidationError(f"Erreur HTTP {resp.status}")
                data = await resp.json()

    except Exception as e:
        logger.exception("Erreur lors de la validation IBAN: %s", e)
        raise IbanValidationError(f"Erreur validation IBAN: {e}")

    valid = data.get("valid", False)
    country = data.get("ibanData", {}).get("countryCode", "")
    bank = data.get("bankData", {}).get("bank", "")

    return {
        "valid": valid,
        "country": country,
        "bank_name": bank,
    }
