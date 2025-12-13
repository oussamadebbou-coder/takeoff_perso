"""
Script de normalisation des données extraites
Applique des normalisations spécifiques par type de champ pour standardiser les valeurs
"""

import logging
from typing import Dict, Any, Optional, List
import re

logger = logging.getLogger(__name__)


# Mapping de normalisation des pays (anglais → français)
COUNTRY_NORMALIZATION = {
    'United Kingdom': 'Royaume-Uni',
    'GB': 'Royaume-Uni',
    'Great Britain': 'Royaume-Uni',
    'UK': 'Royaume-Uni',
    'Ireland': 'Ireland',
    'Irlande': 'Ireland',
    'France': 'France',
    'FR': 'France',
    'Espagne': 'Espagne',
    'Spain': 'Espagne',
    'ES': 'Espagne',
    'Allemagne': 'Allemagne',
    'Germany': 'Allemagne',
    'DE': 'Allemagne',
    'Italie': 'Italie',
    'Italy': 'Italie',
    'IT': 'Italie',
    'Belgique': 'Belgique',
    'Belgium': 'Belgique',
    'BE': 'Belgique',
    'Suisse': 'Suisse',
    'Switzerland': 'Suisse',
    'CH': 'Suisse',
}

# Mapping de normalisation des civilités
CIVILITE_NORMALIZATION = {
    # Monsieur
    'M.': 'Monsieur',
    'M': 'Monsieur',
    'Mr': 'Monsieur',
    'MR.': 'Monsieur',
    'MR': 'Monsieur',
    'Monsieur': 'Monsieur',
    'monsieur': 'Monsieur',
    # Madame
    'Mme': 'Madame',
    'MME': 'Madame',
    'Mme.': 'Madame',
    'MME.': 'Madame',
    'Me': 'Madame',
    'ME': 'Madame',
    'Madame': 'Madame',
    'madame': 'Madame',
    # Mademoiselle
    'Mlle': 'Mademoiselle',
    'MLLE': 'Mademoiselle',
    'Mlle.': 'Mademoiselle',
    'MLLE.': 'Mademoiselle',
    'Mademoiselle': 'Mademoiselle',
}


def normalize_country(value: Any) -> Optional[str]:
    """
    Normalise un nom de pays vers le format attendu.
    
    Args:
        value: Valeur à normaliser (peut être un code ISO, nom anglais, etc.)
        
    Returns:
        Nom de pays normalisé ou None si valeur invalide
    """
    if not value:
        return None
    
    value_str = str(value).strip()
    
    # Vérifier dans le mapping de normalisation
    normalized = COUNTRY_NORMALIZATION.get(value_str, value_str)
    
    # Si la valeur normalisée est différente, la retourner
    if normalized != value_str:
        return normalized
    
    # Sinon, retourner la valeur originale
    return value_str


def normalize_text(text: str) -> str:
    """
    Normalise un texte pour comparaison.
    Gère les accents, la casse, les espaces et caractères spéciaux.
    
    Args:
        text: Texte à normaliser
        
    Returns:
        Texte normalisé (minuscules, sans accents, sans espaces)
    """
    if not text:
        return ""
    
    # Convertir en string et en minuscules
    text = str(text).strip().lower()
    
    # Normaliser les accents (é, è, ê → e, etc.)
    text = text.replace('é', 'e').replace('è', 'e').replace('ê', 'e').replace('ë', 'e')
    text = text.replace('à', 'a').replace('â', 'a').replace('ä', 'a')
    text = text.replace('ù', 'u').replace('û', 'u').replace('ü', 'u')
    text = text.replace('ô', 'o').replace('ö', 'o')
    text = text.replace('î', 'i').replace('ï', 'i')
    text = text.replace('ç', 'c')
    
    # Enlever tous les espaces et caractères non alphanumériques
    text = ''.join(c for c in text if c.isalnum())
    
    return text


def normalize_civilite(value: Any) -> Optional[str]:
    """
    Normalise une civilité vers le format complet.
    
    Args:
        value: Civilité à normaliser (peut être "M.", "Mme", "Monsieur", etc.)
        
    Returns:
        Civilité normalisée ("Monsieur", "Madame", "Mademoiselle") ou None
    """
    if not value:
        return None
    
    value_str = str(value).strip()
    
    # Vérifier dans le mapping de normalisation
    normalized = CIVILITE_NORMALIZATION.get(value_str, value_str)
    
    # Si la valeur normalisée est différente, la retourner
    if normalized != value_str:
        return normalized
    
    # Si la valeur n'est pas dans le mapping mais correspond à un format connu, la normaliser
    value_lower = value_str.lower()
    if value_lower in ['monsieur', 'm.', 'm', 'mr', 'mr.']:
        return 'Monsieur'
    elif value_lower in ['madame', 'mme', 'mme.', 'me']:
        return 'Madame'
    elif value_lower in ['mademoiselle', 'mlle', 'mlle.']:
        return 'Mademoiselle'
    
    # Sinon, retourner la valeur originale
    return value_str


def normalize_address(text: str) -> str:
    """
    Normalise une adresse pour comparaison.
    
    Args:
        text: Adresse à normaliser
        
    Returns:
        Adresse normalisée
    """
    if not text:
        return ""
    
    # Convertir en string et en minuscules
    text = str(text).strip().lower()
    
    # Normaliser les abréviations communes
    text = text.replace('rue', 'r').replace('avenue', 'av').replace('boulevard', 'bd')
    text = text.replace('place', 'pl').replace('chemin', 'ch').replace('impasse', 'imp')
    
    # Normaliser les accents
    text = normalize_text(text)
    
    return text


def normalize_numeric_string(value: Any) -> str:
    """
    Normalise une chaîne numérique en enlevant les zéros de tête.
    
    Args:
        value: Valeur à normaliser (peut être string, int, float)
        
    Returns:
        Chaîne normalisée sans zéros de tête
    """
    if value is None:
        return ""
    
    value_str = str(value).strip()
    
    # Enlever les zéros de tête
    value_str = value_str.lstrip('0')
    
    # Si la chaîne est vide après suppression des zéros, retourner "0"
    if not value_str:
        return "0"
    
    return value_str


def normalize_field_value(field_name: str, value: Any, field_type: Optional[str] = None) -> Any:
    """
    Normalise une valeur selon le nom du champ.
    
    Args:
        field_name: Nom du champ (ex: "pays", "civilite", "enseigne")
        value: Valeur à normaliser
        field_type: Type du champ (optionnel, pour aider à la normalisation)
        
    Returns:
        Valeur normalisée
    """
    if value is None:
        return None
    
    # Normalisation selon le nom du champ
    field_lower = field_name.lower()
    
    # Civilité
    if 'civilite' in field_lower or 'civilité' in field_lower:
        return normalize_civilite(value)
    
    # Pays
    if 'pays' in field_lower or 'country' in field_lower:
        return normalize_country(value)
    
    # Adresse
    if 'adresse' in field_lower or 'address' in field_lower:
        return normalize_address(value)
    
    # Ville
    if 'ville' in field_lower or 'city' in field_lower:
        # Pour les villes, on garde la valeur originale mais on peut normaliser les accents
        # (normalize_text est trop agressif, on garde la casse et les espaces)
        if isinstance(value, str):
            return value.strip()
        return value
    
    # Enseigne
    if 'enseigne' in field_lower or 'shop' in field_lower or 'store' in field_lower:
        # Pour les enseignes, on garde la valeur originale (normalisation trop agressive)
        if isinstance(value, str):
            return value.strip()
        return value
    
    # Numéros (série, facture, etc.)
    if 'numero' in field_lower or 'number' in field_lower or 'serial' in field_lower:
        return normalize_numeric_string(value)
    
    # Par défaut, retourner la valeur telle quelle
    if isinstance(value, str):
        return value.strip()
    
    return value


def normalize_extracted_fields(
    extracted_fields: Dict[str, Any],
    field_definitions: Optional[List[Dict[str, Any]]] = None
) -> Dict[str, Any]:
    """
    Normalise tous les champs extraits selon leur type.
    
    Args:
        extracted_fields: Dictionnaire des champs extraits
        field_definitions: Liste optionnelle de définitions de champs (FieldDef)
                         pour connaître les types de champs
        
    Returns:
        Dictionnaire avec les champs normalisés
    """
    normalized_fields = {}
    
    # Créer un mapping field_name -> field_type depuis field_definitions
    field_types = {}
    if field_definitions:
        for field_def in field_definitions:
            field_name = field_def.get('field') or field_def.get('field_name', '')
            field_type = field_def.get('type', 'string')
            field_types[field_name] = field_type
    
    # Normaliser chaque champ
    for field_name, value in extracted_fields.items():
        field_type = field_types.get(field_name, 'string')
        normalized_value = normalize_field_value(field_name, value, field_type)
        normalized_fields[field_name] = normalized_value
        
        # Logger si la valeur a changé
        if normalized_value != value:
            logger.debug(
                f"Champ '{field_name}' normalisé: '{value}' → '{normalized_value}'"
            )
    
    return normalized_fields

