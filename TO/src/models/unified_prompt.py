"""
Génération de prompt unifié sans dépendance au contexte de campagne
"""

import logging
from typing import Dict, Any, Optional, List
from src.common.utils import load_yaml_config

logger = logging.getLogger(__name__)


def build_unified_prompt(
    fields_to_extract: Optional[List[str]] = None,
    doc_type: Optional[str] = None,
    num_pages: int = 1
) -> str:
    """
    Construit un prompt d'extraction unifié basé uniquement sur les champs à extraire
    
    Args:
        fields_to_extract: Liste des noms de champs à extraire (optionnel)
        doc_type: Type de document (optionnel, pour information)
        num_pages: Nombre de pages du document
        
    Returns:
        Prompt d'extraction formaté
    """
    try:
        config = load_yaml_config('config/models_config.yaml')
        
        # Utiliser le prompt unifié depuis la config
        prompt = config.get('prompt_unified', '')
        
        if not prompt:
            logger.warning("Prompt unifié non trouvé dans la config, utilisation d'un prompt générique")
            prompt = (
                "Tu es un expert en extraction d'informations depuis des documents.\n"
                "Extrais les informations demandées au format JSON.\n"
                "Utilise null pour les champs absents ou non visibles sur le document."
            )
        
        # Ajouter les instructions spécifiques si des champs sont fournis
        if fields_to_extract and len(fields_to_extract) > 0:
            fields_list = sorted(fields_to_extract)
            
            # Construire la liste des champs à extraire
            fields_instruction = f"\n\n📋 CHAMPS À EXTRAIRE ({len(fields_list)} champs):\n"
            for i, field in enumerate(fields_list, 1):
                fields_instruction += f"  {i}. {field}\n"
            
            prompt += fields_instruction
            
            # Ajouter instruction pour utiliser null pour les autres champs
            prompt += (
                f"\n⚠️ IMPORTANT : Extrais UNIQUEMENT les {len(fields_list)} champs listés ci-dessus. "
                f"Pour tous les autres champs, utilise null. Ne tente pas d'extraire d'autres informations."
            )
        
        # Ajouter information sur le type de document si fourni
        if doc_type:
            prompt += f"\n\n📄 Type de document: {doc_type}"
        
        # Ajouter information sur le nombre de pages
        if num_pages > 1:
            prompt += f"\n\n📑 Ce document contient {num_pages} page(s). Analyse toutes les pages pour extraire les informations."
        
        # Instruction finale pour le format JSON
        prompt += (
            "\n\n📤 Retourne les données extraites au format JSON strict, "
            "en respectant exactement les noms de champs demandés."
        )
        
        return prompt
        
    except Exception as e:
        logger.error(f"Erreur lors de la construction du prompt unifié: {e}")
        # Fallback générique
        if fields_to_extract:
            fields_list = sorted(fields_to_extract)
            return (
                f"Tu es un expert en extraction d'informations depuis des documents.\n"
                f"Extrais les {len(fields_list)} champs suivants au format JSON:\n"
                f"{', '.join(fields_list)}\n"
                f"Utilise null pour les champs absents."
            )
        else:
            return (
                "Tu es un expert en extraction d'informations depuis des documents.\n"
                "Extrais les informations visibles sur le document au format JSON.\n"
                "Utilise null pour les champs absents."
            )

