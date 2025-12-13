"""
Génération de prompt unifié sans dépendance au contexte de campagne.
"""

import logging
from typing import Optional, List

from src.common.utils import load_yaml_config

logger = logging.getLogger(__name__)


def build_unified_prompt(
    fields_to_extract: Optional[List[str]] = None,
    doc_type: Optional[str] = None,
    num_pages: int = 1,
) -> str:
    """Construit un prompt d'extraction unifié basé sur les champs à extraire.

    Args:
        fields_to_extract: Liste des noms de champs à extraire (optionnel)
        doc_type: Type de document (optionnel, pour information)
        num_pages: Nombre de pages du document

    Returns:
        Prompt d'extraction formaté
    """
    try:
        config = load_yaml_config("config/models_config.yaml")

        # Prompt de base configurable
        prompt = config.get("prompt_unified", "")

        if not prompt:
            logger.warning(
                "Prompt unifié non trouvé dans la config, utilisation d'un prompt générique"
            )
            prompt = (
                "Tu es un expert en extraction d'informations depuis des documents "
                "(factures, tickets de caisse, justificatifs).\n"
                "Ta mission est d'extraire précisément les informations demandées au format JSON.\n"
                "Utilise null pour les champs absents ou non visibles sur le document."
            )

        # Si une liste de champs est fournie, on la détaille et on ajoute des consignes spécifiques
        if fields_to_extract:
            fields_list = list(fields_to_extract)

            # Liste des champs
            fields_instruction = (
                f"\n\n📋 CHAMPS À EXTRAIRE ({len(fields_list)} champs):\n"
            )
            for i, field in enumerate(fields_list, 1):
                fields_instruction += f"  {i}. {field}\n"

            prompt += fields_instruction

            # Détection de certains champs sensibles pour consignes spécifiques
            lower_fields = {f.lower() for f in fields_list}
            has_siret = "siret" in lower_fields
            has_iban = "iban" in lower_fields

            extra_instructions = []

            if has_siret:
                extra_instructions.append(
                    "- Pour le champ 'siret' :\n"
                    "  * Il doit contenir exactement 14 chiffres (SIRET d'une entreprise française).\n"
                    "  * Cherche-le près des mentions 'SIRET', 'SIREN', 'RCS', ou dans le bloc d'identité de l'enseigne.\n"
                    "  * Si plusieurs SIRET/SIREN sont visibles, choisis celui de l'enseigne qui émet la facture.\n"
                    "  * Ne l'invente jamais : si tu ne le vois pas clairement, renvoie null.\n"
                    "  * Tu peux supprimer les espaces pour ne garder que les chiffres."
                )

            if has_iban:
                extra_instructions.append(
                    "- Pour le champ 'iban' :\n"
                    "  * Renvoie l'IBAN complet tel qu'il apparaît sur le document (lettres + chiffres).\n"
                    "  * Cherche-le près des mentions 'IBAN', 'RIB', ou dans le bloc coordonnées bancaires.\n"
                    "  * Ne l'invente jamais : si tu ne le vois pas clairement, renvoie null."
                )

            if extra_instructions:
                prompt += (
                    "\n\n📌 CONSIGNES SPÉCIFIQUES POUR CERTAINS CHAMPS :\n"
                    + "\n".join(extra_instructions)
                )

            # Consigne globale
            prompt += (
                f"\n\n⚠️ IMPORTANT : Extrais UNIQUEMENT les {len(fields_list)} champs listés ci-dessus. "
                "Pour tous les autres champs, utilise null. Ne tente pas d'extraire d'autres informations."
            )

        # Infos sur le type de document
        if doc_type:
            prompt += f"\n\n📄 Type de document: {doc_type}"

        # Infos sur le nombre de pages
        if num_pages > 1:
            prompt += (
                f"\n\n📑 Ce document contient {num_pages} page(s). "
                "Analyse toutes les pages pour extraire les informations."
            )

        # Format de sortie
        prompt += (
            "\n\n📤 Retourne les données extraites au format JSON strict, "
            "en respectant exactement les noms de champs demandés, "
            "sans aucun texte avant ou après le JSON."
        )

        return prompt

    except Exception as e:
        logger.error(f"Erreur lors de la construction du prompt unifié: {e}")
        # Fallback générique
        if fields_to_extract:
            fields_list = sorted(fields_to_extract)
            return (
                "Tu es un expert en extraction d'informations depuis des documents.\n"
                f"Extrais les {len(fields_list)} champs suivants au format JSON:\n"
                f"{', '.join(fields_list)}\n"
                "Utilise null pour les champs absents."
            )
        else:
            return (
                "Tu es un expert en extraction d'informations depuis des documents.\n"
                "Extrais les informations visibles sur le document au format JSON.\n"
                "Utilise null pour les champs absents."
            )
