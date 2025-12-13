"""
Schémas Pydantic CORRIGÉS pour la validation des données extraites.
Basés sur l'analyse réelle des taux de complétion des CSV.
Un schéma par campagne + schémas d'évaluation.
"""

from pydantic import BaseModel, Field, validator
from typing import Optional, List, Dict, Any, Union
from datetime import datetime


# ============================================================
# SCHÉMAS D'ÉVALUATION (communs à toutes les campagnes)
# ============================================================

class DocumentInfo(BaseModel):
    """Informations sur un document"""
    document_id: str
    png_paths: List[str]
    participation_id: Optional[str] = None
    campagne_id: Optional[str] = None
    type_document: str = "facture"
    nombre_pages: int = 1
    pages_png: Optional[List[str]] = None
    original_path: Optional[str] = None
    
    def __init__(self, **data):
        if 'pages_png' not in data and 'png_paths' in data:
            data['pages_png'] = data['png_paths']
        super().__init__(**data)
    
    class Config:
        extra = "allow"


class DocumentEvaluation(BaseModel):
    """Évaluation d'un document"""
    document_id: str
    participation_id: Optional[str] = None
    type_document: str = "facture"
    exploitable: bool = True
    red_flag: Optional[Union[str, bool]] = None 
    precision_document: Optional[float] = None
    taux_completion_document: Optional[float] = None
    score_qualite_document: Optional[float] = None
    donnees_extraites: Optional[Any] = None
    donnees_verite_terrain: Optional[Dict] = None
    champs_evalues: Optional[Dict] = None
    erreurs: List[str] = [] 
    temps_traitement_ms: float = 0.0
    cout_inference: float = 0.0
    
    class Config:
        extra = "allow"


class ParticipationEvaluation(BaseModel):
    """Évaluation d'une participation (peut contenir plusieurs documents)"""
    participation_id: str
    nombre_documents: int = 0
    documents_exploitables: int = 0
    precision_participation: float = 0.0
    taux_completion_participation: float = 0.0
    documents: List[DocumentEvaluation] = []
    temps_traitement_ms: float = 0.0
    cout_inference: float = 0.0
    
    class Config:
        extra = "allow"


class CampagneEvaluation(BaseModel):
    """Évaluation globale d'une campagne"""
    campagne_id: str
    nom_campagne: str
    modele_utilise: str
    nombre_participations: int = 0
    nombre_documents_total: int = 0
    taux_exploitabilite: float = 0.0
    nombre_red_flags: int = 0
    distribution_red_flags: Dict[str, int] = {}
    precision_globale: float = 0.0
    score_pondere_metier: float = 0.0
    taux_participations_validables: float = 0.0
    performance_par_type: Dict[str, Dict] = {}
    performance_par_champ: Dict[str, Dict] = {}
    temps_traitement_total_ms: float = 0.0
    cout_total_inference: float = 0.0
    cout_moyen_par_participation: float = 0.0
    cout_moyen_par_document: float = 0.0
    timestamp_evaluation: str = Field(default_factory=lambda: datetime.now().isoformat())
    resultats_documents: List[DocumentEvaluation] = []
    
    class Config:
        extra = "allow"


# ============================================================
# BEKO - Électroménager (19 champs obligatoires + 2 optionnels)
# ============================================================

class BekoDocumentExtraction(BaseModel):
    """Schéma d'extraction pour la campagne Beko (électroménager)"""
    
    # Informations personnelles (4 champs obligatoires)
    civilite: str = Field(..., description="Civilité (M., Mme, Mlle)")
    prenom: str = Field(..., description="Prénom du client")
    nom: str = Field(..., description="Nom du client")
    telephone: str = Field(..., description="Numéro de téléphone")
    
    # Adresse (5 champs: 4 obligatoires + 1 optionnel)
    adresse: str = Field(..., description="Adresse complète")
    complement_adresse: Optional[str] = Field(None, description="Complément d'adresse (16% rempli)")
    code_postal: Union[str, int] = Field(..., description="Code postal")
    ville: str = Field(..., description="Ville")
    pays: str = Field(..., description="Pays")
    siret: Optional[str] = Field(None, description="Numéro SIRET de l'entreprise (14 chiffres, sans espaces)")
    
    # Point de vente (3 champs obligatoires)
    enseigne: str = Field(..., description="Nom de l'enseigne")
    code_postal_pdv: Union[str, int] = Field(..., description="Code postal du point de vente")
    ville_pdv: str = Field(..., description="Ville du point de vente")
    
    # Informations facture (1 champ obligatoire + 1 optionnel)
    date_achat: str = Field(..., description="Date d'achat (format YYYY-MM-DD)")
    numero_facture: Optional[str] = Field(None, description="Numéro de facture (81% rempli)")
    
    # Produits (3 champs obligatoires)
    references: str = Field(..., description="Références produits (noms commerciaux)")
    gencode: str = Field(..., description="Code-barres/EAN")
    numero_serie: str = Field(..., description="Numéro de série")
    iban: Optional[str] = Field(
        None,
        description="IBAN du client si présent sur le document"
    )
    @validator('date_achat')
    def validate_date(cls, v):
        if v is not None and v != '':
            try:
                datetime.strptime(v, '%Y-%m-%d')
            except ValueError:
                for fmt in ['%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d', '%d/%m/%y']:
                    try:
                        dt = datetime.strptime(v, fmt)
                        return dt.strftime('%Y-%m-%d')
                    except ValueError:
                        continue
        return v
    
    class Config:
        extra = "forbid"


# ============================================================
# WEBER - Barbecues (11 champs obligatoires + 2 optionnels)
# ============================================================

class WeberDocumentExtraction(BaseModel):
    """Schéma d'extraction pour la campagne Weber (barbecues)"""
    
    # Informations personnelles (2 champs obligatoires)
    prenom: str = Field(..., description="Prénom")
    nom: str = Field(..., description="Nom")
    
    # Adresse (4 champs: 3 obligatoires + 1 optionnel)
    adresse: str = Field(..., description="Adresse")
    complement_adresse: Optional[str] = Field(None, description="Complément d'adresse (45% rempli)")
    ville: str = Field(..., description="Ville")
    pays: str = Field(..., description="Pays")
    siret: Optional[str] = Field(None, description="Numéro SIRET de l'entreprise (14 chiffres, sans espaces)")
    
    # Point de vente (1 champ obligatoire)
    enseigne: str = Field(..., description="Enseigne")
    
    # Produits (3 champs obligatoires)
    references: str = Field(..., description="Références produits (NOMS commerciaux comme 'Spirit E425', 'Slate 76cm')")
    gencode: str = Field(..., description="Code-barres/EAN (codes numériques extraits des documents code-barres)")
    numero_serie: str = Field(..., description="Numéro de série")
    
    # Facture (2 champs: 1 obligatoire + 1 optionnel)
    date_achat: str = Field(..., description="Date d'achat (format YYYY-MM-DD)")
    numero_facture: Optional[str] = Field(None, description="Numéro de facture (65% rempli)")
    iban: Optional[str] = Field(
        None,
        description="IBAN du client si présent sur le document"
    )
    @validator('date_achat')
    def validate_date(cls, v):
        if v is not None and v != '':
            try:
                datetime.strptime(v, '%Y-%m-%d')
            except ValueError:
                for fmt in ['%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d', '%d/%m/%y']:
                    try:
                        dt = datetime.strptime(v, fmt)
                        return dt.strftime('%Y-%m-%d')
                    except ValueError:
                        continue
        return v
    
    class Config:
        extra = "forbid"


# ============================================================
# SPEEDY - Pneumatiques (20 champs obligatoires + 3 optionnels)
# ============================================================

class SpeedyDocumentExtraction(BaseModel):
    """Schéma d'extraction pour la campagne Speedy (pneumatiques)"""
    
    # Informations personnelles (5 champs: 3 obligatoires + 2 optionnels)
    civilite: str = Field(..., description="Civilité")
    prenom: str = Field(..., description="Prénom")
    nom: str = Field(..., description="Nom")
    telephone: Optional[str] = Field(None, description="Téléphone (93% rempli)")
    date_naissance: Optional[str] = Field(None, description="Date/année de naissance (extrait depuis la carte grise)")
    
    # Adresse (5 champs: 4 obligatoires + 1 optionnel)
    adresse: str = Field(..., description="Adresse")
    complement_adresse: Optional[str] = Field(None, description="Complément d'adresse (13% rempli)")
    code_postal: Union[str, int] = Field(..., description="Code postal")
    ville: str = Field(..., description="Ville")
    pays: str = Field(..., description="Pays")
    siret: Optional[str] = Field(None, description="Numéro SIRET de l'entreprise (14 chiffres, sans espaces)")
    
    # Point de vente (4 champs obligatoires)
    enseigne: str = Field(..., description="Enseigne")
    point_vente: str = Field(..., description="Point de vente")
    code_postal_pdv: Union[str, int] = Field(..., description="Code postal point de vente")
    ville_pdv: str = Field(..., description="Ville point de vente")
    
    # Produits (5 champs obligatoires)
    references: str = Field(..., description="Références produits (dimensions pneus)")
    gencode: str = Field(..., description="Gencode/EAN (dimensions pneus)")
    nombre_references: int = Field(..., description="Nombre de références")
    numero_serie: str = Field(..., description="Numéro de série du véhicule (VIN)")
    profil_pneumatiques: str = Field(..., description="Profil des pneumatiques")
    
    # Facture (2 champs obligatoires)
    numero_facture: str = Field(..., description="Numéro de facture (99.5% rempli)")
    date_achat: str = Field(..., description="Date d'achat (format YYYY-MM-DD)")
    iban: Optional[str] = Field(
        None,
        description="IBAN du client si présent sur le document"
    )
    @validator('references', pre=True)
    def convert_references_list_to_string(cls, v):
        if v is None:
            return None
        if isinstance(v, list):
            return ', '.join([str(item).strip() for item in v if item is not None and str(item).strip()])
        return str(v) if v else None
    
    @validator('date_achat', 'date_naissance')
    def validate_date(cls, v):
        if v is not None and v != '':
            try:
                datetime.strptime(v, '%Y-%m-%d')
            except ValueError:
                # Accepter aussi les années seules (YYYY) pour date_naissance
                if len(str(v).strip()) == 4 and str(v).strip().isdigit():
                    return str(v).strip()
                for fmt in ['%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d', '%d/%m/%y']:
                    try:
                        dt = datetime.strptime(v, fmt)
                        return dt.strftime('%Y-%m-%d')
                    except ValueError:
                        continue
        return v
    
    class Config:
        extra = "forbid"


# ============================================================
# VILEDA - Produits ménagers (14 champs obligatoires + 3 optionnels)
# ============================================================

class ViledaDocumentExtraction(BaseModel):
    """Schéma d'extraction pour la campagne Vileda (produits ménagers)"""
    
    # Informations personnelles (1 champ obligatoire)
    # prenom et nom : EXCLUS du schéma car trop peu présents sur les tickets de caisse
    # Ces informations peuvent être dans le CSV mais ne sont pas visibles sur les documents
    # prenom: str = Field(..., description="Prénom")  # EXCLU : trop peu présent sur tickets
    # nom: str = Field(..., description="Nom")  # EXCLU : trop peu présent sur tickets
    civilite: str = Field(..., description="Civilité")
    
    # Adresse : EXCLUE du schéma car ces informations ne sont pas toujours présentes sur les tickets de caisse
    # Les coordonnées dans le CSV peuvent provenir d'autres sources (formulaire, etc.) et ne sont pas forcément
    # visibles sur le document. Le champ pays peut être déduit de l'adresse si celle-ci est présente.
    # adresse: str = Field(..., description="Adresse")  # EXCLU : pas toujours présent sur tickets
    # complement_adresse: Optional[str] = Field(None, description="Complément d'adresse")  # EXCLU
    # code_postal: Union[str, int] = Field(..., description="Code postal")  # EXCLU : pas toujours présent sur tickets
    # ville: str = Field(..., description="Ville")  # EXCLU : pas toujours présent sur tickets
    # pays: str = Field(..., description="Pays")  # EXCLU : peut être déduit de l'adresse mais pas toujours présent
    
    # Point de vente (2 champs: 1 obligatoire + 1 optionnel)
    enseigne: str = Field(..., description="Enseigne")
    code_postal_pdv: Optional[Union[str, int]] = Field(None, description="Code postal point de vente (65% rempli)")
    
    # Produits (3 champs obligatoires)
    references: str = Field(..., description="Références produits")
    gencode: str = Field(..., description="Gencode/EAN (codes-barres extraits des documents code-barres)")
    nombre_references: int = Field(..., description="Nombre de références")
    
    # Facture (3 champs: 2 obligatoires + 1 optionnel)
    numero_facture: str = Field(..., description="Numéro de facture")
    date_achat: str = Field(..., description="Date d'achat (format YYYY-MM-DD)")
    detail_prix: Optional[Union[float, List[float]]] = Field(None, description="Détail des prix (77% rempli)")
    iban: Optional[str] = Field(
        None,
        description="IBAN du client si présent sur le document"
    )
    @validator('date_achat')
    def validate_date(cls, v):
        if v is not None and v != '':
            try:
                datetime.strptime(v, '%Y-%m-%d')
            except ValueError:
                for fmt in ['%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d', '%d/%m/%y']:
                    try:
                        dt = datetime.strptime(v, fmt)
                        return dt.strftime('%Y-%m-%d')
                    except ValueError:
                        continue
        return v


class Config:
        extra = "forbid"


# ============================================================
# NATHAN - Jeux éducatifs (14 champs obligatoires + 3 optionnels)
# ============================================================

class NathanDocumentExtraction(BaseModel):
    """Schéma d'extraction pour la campagne Nathan (jeux éducatifs)"""
    
    # Informations personnelles (3 champs obligatoires)
    civilite: str = Field(..., description="Civilité")
    prenom: str = Field(..., description="Prénom du client")
    nom: str = Field(..., description="Nom du client")
    
    # Adresse : EXCLUE du schéma car ces informations ne sont pas toujours présentes sur les tickets de caisse
    # Les coordonnées dans le CSV peuvent provenir d'autres sources (formulaire, etc.) et ne sont pas forcément
    # visibles sur le document. Le champ pays peut être déduit de l'adresse si celle-ci est présente.
    # adresse: str = Field(..., description="Adresse")  # EXCLU : pas toujours présent sur tickets
    # complement_adresse: Optional[str] = Field(None, description="Complément d'adresse")  # EXCLU
    # code_postal: Union[str, int] = Field(..., description="Code postal")  # EXCLU : pas toujours présent sur tickets
    # ville: str = Field(..., description="Ville")  # EXCLU : pas toujours présent sur tickets
    # pays: str = Field(..., description="Pays")  # EXCLU : peut être déduit de l'adresse mais pas toujours présent
    
    # Point de vente (1 champ obligatoire)
    enseigne: str = Field(..., description="Enseigne")
    
    # Produits (4 champs obligatoires)
    references: str = Field(..., description="Références produits")
    gencode: str = Field(..., description="Gencode/EAN (codes-barres extraits des documents code-barres)")
    nombre_references: int = Field(..., description="Nombre de références")
    numero_serie: str = Field(..., description="Numéro de série")
    
    # Facture (3 champs: 2 obligatoires + 1 optionnel)
    date_achat: str = Field(..., description="Date d'achat (format YYYY-MM-DD)")
    numero_facture: Optional[str] = Field(None, description="Numéro de facture (89% rempli)")
    detail_prix: Optional[Union[float, List[float]]] = Field(None, description="Détail des prix (45% rempli)")
    iban: Optional[str] = Field(
        None,
        description="IBAN du client si présent sur le document"
    )
    @validator('date_achat')
    def validate_date(cls, v):
        if v is not None and v != '':
            try:
                datetime.strptime(v, '%Y-%m-%d')
            except ValueError:
                for fmt in ['%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d', '%d/%m/%y']:
                    try:
                        dt = datetime.strptime(v, fmt)
                        return dt.strftime('%Y-%m-%d')
                    except ValueError:
                        continue
        return v


class Config:
        extra = "forbid"


# ============================================================
# Mapping des schémas
# ============================================================

# ============================================================
# SCHÉMA DE CONTRÔLE QUALITÉ
# ============================================================

class ImageQualityCheck(BaseModel):
    """Résultat du contrôle qualité d'une image"""
    image_path: str
    exploitable: bool = True
    red_flag: Optional[Union[str, bool]] = None
    categorie_red_flag: Optional[str] = None
    resolution_ok: bool = True
    contrast_ok: bool = True
    blur_ok: bool = True
    brightness_ok: bool = True
    file_size_mb: float = 0.0
    
    class Config:
        extra = "allow"


# ============================================================
# SCHÉMA GÉNÉRIQUE (legacy - pour compatibilité)
# ============================================================

class FactureTicketExtraction(BaseModel):
    """Schéma générique pour les données extraites (legacy/compatibilité)
    
    Ce schéma est flexible et accepte n'importe quel champ.
    Utilisé comme type de retour générique dans les extracteurs.
    """
    class Config:
        extra = "allow"


# ============================================================
# MAPPING DES SCHÉMAS PAR CAMPAGNE
# ============================================================

SCHEMA_MAPPING = {
    'beko': BekoDocumentExtraction,
    'weber': WeberDocumentExtraction,
    'speedy': SpeedyDocumentExtraction,
    'vileda': ViledaDocumentExtraction,
    'nathan': NathanDocumentExtraction,
}


def get_schema_class(campaign_id: str):
    """
    Retourne la classe Pydantic correspondant à la campagne.
    
    Args:
        campaign_id: ID de la campagne (ex: 'beko', 'weber')
        
    Returns:
        Classe Pydantic
        
    Raises:
        ValueError: Si la campagne n'existe pas
    """
    if campaign_id not in SCHEMA_MAPPING:
        available = ', '.join(SCHEMA_MAPPING.keys())
        raise ValueError(
            f"Campagne '{campaign_id}' inconnue. "
            f"Campagnes disponibles: {available}"
        )
    
    return SCHEMA_MAPPING[campaign_id]