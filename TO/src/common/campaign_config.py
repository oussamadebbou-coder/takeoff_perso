"""
Configuration centralisée pour toutes les campagnes d'évaluation.
Définit les paramètres spécifiques à chaque campagne.
"""

from typing import Dict, Any

# Mapping des colonnes CSV vers les champs du schéma Pydantic pour chaque campagne
CSV_TO_SCHEMA_MAPPING: Dict[str, Dict[str, str]] = {
    'beko': {
        'Civilité': 'civilite',
        'Prénom': 'prenom',
        'Nom': 'nom',
        'Raison Sociale': 'raison_sociale',
        'Téléphone': 'telephone',
        'Email': 'email',
        'Date / année de naissance': 'date_naissance',
        'Adresse': 'adresse',
        'Complément adresse': 'complement_adresse',
        'Code postal': 'code_postal',
        'Ville': 'ville',
        'Pays': 'pays',
        'Iban': 'iban',
        'Enseigne': 'enseigne',
        'Point de vente': 'point_vente',
        'Code postal Point de vente': 'code_postal_pdv',
        'Ville Point de vente': 'ville_pdv',
        "Date d'achat": 'date_achat',
        "Numero de facture ou ticket de caisse": 'numero_facture',
        'Montant total de la facture': 'montant_total',
        'Detail des prix': 'montant_eligible',
        'Références': 'references',
        'Numero de série': 'numero_serie',
    },
    'nathan': {
        'Civilité': 'civilite',
        'Prénom': 'prenom',
        'Nom': 'nom',
        'Raison Sociale': 'raison_sociale',
        'Téléphone': 'telephone',
        'Email': 'email',
        'Date / année de naissance': 'date_naissance',
        'Adresse': 'adresse',
        'Complément adresse': 'complement_adresse',
        'Code postal': 'code_postal',
        'Ville': 'ville',
        'Pays': 'pays',
        'Iban': 'iban',
        'Enseigne': 'enseigne',
        'Point de vente': 'point_vente',
        'Code postal Point de vente': 'code_postal_pdv',
        'Ville Point de vente': 'ville_pdv',
        'Références': 'references',
        'Gencode': 'gencode',
        'Nombre de références': 'nombre_references',
        'Numero de série': 'numero_serie',
        'Detail des prix': 'detail_prix',
        'Montant total de la facture': 'montant_total',
        "Date d'achat": 'date_achat',
        "Numero de facture ou ticket de caisse": 'numero_facture',
        'Facture d\'achat ou ticket de caisse': 'facture_filename',
        "Le code-barres original découpé sur l'emballage du produit acheté": 'code_barre_emballage_filename',
    },
    'speedy': {
        'Civilité': 'civilite',
        'Prénom': 'prenom',
        'Nom': 'nom',
        'Raison Sociale': 'raison_sociale',
        'Téléphone': 'telephone',
        'Email': 'email',
        'Date / année de naissance': 'date_naissance',
        'Adresse': 'adresse',
        'Complément adresse': 'complement_adresse',
        'Code postal': 'code_postal',
        'Ville': 'ville',
        'Pays': 'pays',
        'Iban': 'iban',
        'Enseigne': 'enseigne',
        'Point de vente': 'point_vente',
        'Code postal Point de vente': 'code_postal_pdv',
        'Ville Point de vente': 'ville_pdv',
        'Références': 'references',
        'Gencode': 'gencode',
        'Nombre de références': 'nombre_references',
        'Numero de série': 'numero_serie',
        'Profil des pneumatiques': 'profil_pneumatiques',
        'Detail des prix': 'detail_prix',
        'Montant total de la facture': 'montant_total',
        "Date d'achat": 'date_achat',
        "Numero de facture ou ticket de caisse": 'numero_facture',
        'Facture d\'achat': 'facture_filename',
        'Code-barres emballage': 'code_barre_emballage_filename',
        'Preuve montage': 'preuve_montage_filename',
        'Photo profil': 'photo_profil_filename',
    },
    'vileda': {
        'Civilité': 'civilite',
        'Prénom': 'prenom',
        'Nom': 'nom',
        'Raison Sociale': 'raison_sociale',
        'Téléphone': 'telephone',
        'Email': 'email',
        'Date / année de naissance': 'date_naissance',
        'Adresse': 'adresse',
        'Complément adresse': 'complement_adresse',
        'Code postal': 'code_postal',
        'Ville': 'ville',
        'Pays': 'pays',
        'Enseigne': 'enseigne',
        'Point de vente': 'point_vente',
        'Code postal Point de vente': 'code_postal_pdv',
        'Ville Point de vente': 'ville_pdv',
        'Références': 'references',
        'Gencode': 'gencode',
        'Nombre de références': 'nombre_references',
        'Numero de série': 'numero_serie',
        'Detail des prix': 'detail_prix',
        'Montant total de la facture': 'montant_total',
        "Date d'achat": 'date_achat',
        "Numero de facture ou ticket de caisse": 'numero_facture',
        'Facture d\'achat ou ticket de caisse': 'facture_filename',
        "Le code-barres original découpé sur l'emballage du produit acheté": 'code_barre_emballage_filename',
    },
    'weber': {
        'Civilité': 'civilite',
        'Prénom': 'prenom',
        'Nom': 'nom',
        'Raison Sociale': 'raison_sociale',
        'Téléphone': 'telephone',
        'Email': 'email',
        'Date / année de naissance': 'date_naissance',
        'Adresse': 'adresse',
        'Complément adresse': 'complement_adresse',
        'Code postal': 'code_postal',
        'Ville': 'ville',
        'Pays': 'pays',
        'Iban': 'iban',
        'Enseigne': 'enseigne',
        'Point de vente': 'point_vente',
        'Code postal Point de vente': 'code_postal_pdv',
        'Ville Point de vente': 'ville_pdv',
        'Références': 'references',
        'Gencode': 'gencode',
        'Numero de série': 'numero_serie',
        'Detail des prix': 'detail_prix',
        'Montant total de la facture': 'montant_total',
        "Date d'achat": 'date_achat',
        "Numero de facture ou ticket de caisse": 'numero_facture',
        'Facture d\'achat ou ticket de caisse': 'facture_filename',
        "Le code-barres original découpé sur l'emballage du produit acheté": 'code_barre_emballage_filename',
    },
}

# Configuration des campagnes
CAMPAIGNS: Dict[str, Dict[str, Any]] = {
    'beko': {
        'csv_file': 'df_beko_evaluation_filtered.csv',
        'image_column': "Facture d'achat ou ticket de caisse",
        'document_columns': [
            "Facture d'achat ou ticket de caisse",
            "Numéro de série",
        ],
        'schema_class': 'beko',
        'prompt_key': 'prompt_beko',
        'description': 'Campagne Beko - Électroménager',
        'nb_fields': 24,
        # Documents à exclure des évaluations (incohérences entre document et CSV)
        'excluded_document_ids': [
            'beko_part_22_numero_serie_0',  # Incohérence entre document et CSV
        ],
    },
    'nathan': {
        'csv_file': 'df_nathan_evaluation_filtered.csv',
        'image_column': "Facture d'achat ou ticket de caisse",
        'document_columns': [
            "Facture d'achat ou ticket de caisse",
            "Le code-barres original découpé sur l'emballage du produit acheté",
        ],
        'schema_class': 'nathan',
        'prompt_key': 'prompt_nathan',
        'description': 'Campagne Nathan - Jeux éducatifs',
        'nb_fields': 27,
    },
    'speedy': {
        'csv_file': 'df_speedy_evaluation_filtered.csv',
        'image_column': "Facture d'achat",
        'document_columns': [
            "Facture d'achat",
            "Carte grise du véhicule",
        ],
        'schema_class': 'speedy',
        'prompt_key': 'prompt_speedy',
        'description': 'Campagne Speedy - Pneumatiques',
        'nb_fields': 30,
    },
    'vileda': {
        'csv_file': 'df_vileda_evaluation_filtered.csv',
        'image_column': "Facture d'achat ou ticket de caisse",
        'document_columns': [
            "Facture d'achat ou ticket de caisse",
            "Le code-barres original découpé sur l'emballage du produit acheté",
        ],
        'schema_class': 'vileda',
        'prompt_key': 'prompt_vileda',
        'description': 'Campagne Vileda - Produits ménagers',
        'nb_fields': 28,
    },
    'weber': {
        'csv_file': 'df_weber_evaluation_filtered.csv',
        'image_column': "Facture d'achat ou ticket de caisse",
        'document_columns': [
            "Facture d'achat ou ticket de caisse",
            "Le code-barres original découpé sur l'emballage du produit acheté",
        ],
        'schema_class': 'weber',
        'prompt_key': 'prompt_weber',
        'description': 'Campagne Weber - Barbecues',
        'nb_fields': 26,
    },
}

# Fonctions utilitaires
def get_campaign_config(campaign_name: str) -> Dict[str, Any]:
    if campaign_name not in CAMPAIGNS:
        available = ', '.join(CAMPAIGNS.keys())
        raise ValueError(f"Campagne '{campaign_name}' inconnue. Campagnes disponibles: {available}")
    return CAMPAIGNS[campaign_name].copy()

def list_campaigns() -> list:
    return list(CAMPAIGNS.keys())

def get_campaign_description(campaign_name: str) -> str:
    config = get_campaign_config(campaign_name)
    return config['description']

AVAILABLE_MODELS = [
    'gemini_flash_2_0',
    'gemini_flash_2_5',
    'gemini_pro_2_5',
    'claude_sonnet_4_5',
]

AVAILABLE_DSPY_MODELS = [
    'gemini_flash_2_0_dspy',
    'gemini_flash_2_5_dspy',
    'gemini_pro_2_5_dspy',
    'claude_sonnet_4_5_dspy',
]

def get_all_models(include_dspy: bool = True) -> list:
    models = AVAILABLE_MODELS.copy()
    if include_dspy:
        models.extend(AVAILABLE_DSPY_MODELS)
    return models

def get_csv_to_schema_mapping(campaign_name: str) -> Dict[str, str]:
    if campaign_name not in CSV_TO_SCHEMA_MAPPING:
        available = ', '.join(CSV_TO_SCHEMA_MAPPING.keys())
        raise ValueError(f"Mapping inconnu pour la campagne '{campaign_name}'. Campagnes disponibles: {available}")
    return CSV_TO_SCHEMA_MAPPING[campaign_name].copy()
