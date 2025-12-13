# src/common/ai_detector.py
"""
Détection d'images générées par IA via OpenAI Vision (GPT-4o / GPT-4o-mini).

Expose :
    async def get_ai_generated_score_from_image(image_bytes: bytes) -> float

Retour :
    Un score entre 0.0 et 1.0 indiquant la probabilité que le document
    soit généré ou manipulé artificiellement.
"""

from typing import Optional
import os
import json
import base64
import logging
from openai import OpenAI

logger = logging.getLogger(__name__)


class AIDetectorError(Exception):
    """Erreur lors de la détection IA via OpenAI Vision."""


def _get_client() -> OpenAI:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise AIDetectorError("OPENAI_API_KEY manquant dans l'environnement")

    return OpenAI(api_key=api_key)


async def get_ai_generated_score_from_image(image_bytes: bytes) -> Optional[float]:
    """
    Utilise OpenAI Vision pour estimer si le document est généré par IA.

    :param image_bytes: contenu binaire du fichier (PNG, JPG, PDF image)
    :return: score ∈ [0.0, 1.0]
    """
    if not image_bytes:
        raise AIDetectorError("image_bytes est vide")

    client = _get_client()
    # Tu peux changer ce modèle dans ton .env si tu veux (gpt-4o, gpt-4.1-mini, etc.)
    model_name = os.getenv("OPENAI_VISION_MODEL", "gpt-4o-mini")

    # Encodage base64 de l'image pour data URL
    b64_img = base64.b64encode(image_bytes).decode("utf-8")

    system_msg = (
        "Tu es un détecteur d'images de documents générés par IA. "
        "On t'envoie une facture ou un document similaire. "
        "Tu dois estimer la probabilité qu'il soit généré artificiellement "
        "(IA, deepfake, rendu synthétique) plutôt qu'un scan/photo d'un vrai document.\n\n"
        "Réponds STRICTEMENT avec un JSON et rien d'autre, de la forme :\n"
        '{"score": 0.0}\n'
        "où 'score' est un nombre entre 0.0 (document sûrement authentique) "
        "et 1.0 (document presque certainement généré)."
    )

    messages = [
        {
            "role": "system",
            "content": system_msg,
        },
        {
            "role": "user",
            "content": [
                {
                    "type": "input_text",
                    "text": "Analyse ce document et retourne UNIQUEMENT le JSON demandé.",
                },
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/png;base64,{b64_img}"
                    },
                },
            ],
        },
    ]

    try:
        resp = client.chat.completions.create(
            model=model_name,
            messages=messages,
            max_tokens=128,
            temperature=0.0,
        )
    except Exception as e:
        logger.exception("Erreur OpenAI Vision: %s", e)
        raise AIDetectorError(f"Erreur OpenAI Vision: {e}")

    # Parsing du JSON renvoyé par le modèle
    try:
        content = resp.choices[0].message.content
        if not content:
            raise AIDetectorError("Réponse vide d'OpenAI Vision")

        raw = content.strip()
        data = json.loads(raw)
        score = float(data.get("score"))
        # clamp entre 0 et 1
        score = max(0.0, min(1.0, score))
        return score
    except Exception as e:
        logger.error("Erreur parsing JSON Vision: %s (raw=%r)", e, locals().get("raw", None))
        raise AIDetectorError(f"Erreur parsing JSON Vision: {e}")
