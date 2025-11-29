"""
Schémas Pydantic pour la validation des données extraites.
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
    pages_png: Optional[List[str]] = None  # Alias pour png_paths
    original_path: Optional[str] = None
    
    def __init__(self, **data):
        # Si pages_png n'est pas fourni, utiliser png_paths
        if 'pages_png' not in data and 'png_paths' in data:
            data['pages_png'] = data['png_paths']
        super().__init__(**data)
    
    class Config:
        extra = "allow"


class FactureTicketExtraction(BaseModel):
    """Schéma générique pour les données extraites (legacy)"""
    # Ce schéma est flexible et accepte n'importe quel champ
    class Config:
        extra = "allow"


class DocumentEvaluation(BaseModel):
    """Évaluation d'un document"""
    document_id: str
    participation_id: Optional[str] = None
    type_document: str = "facture"
    exploitable: bool = True
    red_flag: Optional[Union[str, bool]] = None 
    precision_document: Optional[float] = None  # None pour documents rejetés par contrôle qualité
    taux_completion_document: Optional[float] = None  # None pour documents rejetés par contrôle qualité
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
    dimensions: Optional[tuple] = None
    
    class Config:
        extra = "allow"

# ============================================================
# BEKO - Électroménager (24 champs)
# ============================================================

class BekoDocumentExtraction(BaseModel):
    """Schéma d'extraction pour la campagne Beko (électroménager)"""
    
    # Informations personnelles (4 champs)
    civilite: str = Field(..., description="Civilité (M., Mme, Mlle)")
    prenom: str = Field(..., description="Prénom du client")
    nom: str = Field(..., description="Nom du client")
    telephone: Optional[str] = Field(None, description="Numéro de téléphone")
    email: Optional[str] = Field(None, description="Adresse email")
    
    # Adresse (5 champs)
    adresse: str = Field(..., description="Adresse complète")
    complement_adresse: Optional[str] = Field(None, description="Complément d'adresse")
    code_postal: Union[str, int] = Field(..., description="Code postal")
    ville: str = Field(..., description="Ville")
    pays: str = Field(..., description="Pays")
    
    # Point de vente (3 champs)
    enseigne: str = Field(..., description="Nom de l'enseigne")
    code_postal_pdv: Union[str, int] = Field(..., description="Code postal du point de vente")
    ville_pdv: str = Field(..., description="Ville du point de vente")
    
    # Informations facture (3 champs)
    numero_facture: Optional[str] = Field(None, description="Numéro de facture")
    date_achat: Optional[str] = Field(None, description="Date d'achat")
    montant_total: float = Field(..., description="Montant total")
    
    # Produits (3 champs)
    references: str = Field(..., description="Références produits")
    gencode: Optional[str] = Field(None, description="Code-barres/EAN")
    numero_serie: str = Field(..., description="Numéro de série")
    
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
# NATHAN - Jeux éducatifs (27 champs)
# ============================================================

class NathanDocumentExtraction(BaseModel):
    """Schéma d'extraction pour la campagne Nathan (jeux éducatifs)"""
    
    # Informations personnelles (5 champs)
    civilite: str = Field(..., description="Civilité")
    prenom: str = Field(..., description="Prénom du client")
    nom: str = Field(..., description="Nom du client")
    email: Optional[str] = Field(None, description="Email")
    date_naissance: Optional[str] = Field(None, description="Date/année de naissance")
    
    # Adresse (5 champs)
    adresse: str = Field(..., description="Adresse")
    complement_adresse: Optional[str] = Field(None, description="Complément d'adresse")
    code_postal: Union[str, int] = Field(..., description="Code postal")
    ville: str = Field(..., description="Ville")
    pays: str = Field(..., description="Pays")
    
    # Point de vente (4 champs)
    enseigne: str = Field(..., description="Enseigne")
    point_vente: str = Field(..., description="Point de vente")
    code_postal_pdv: Union[str, int] = Field(..., description="Code postal point de vente")
    ville_pdv: str = Field(..., description="Ville point de vente")
    
    # Produits (4 champs)
    references: str = Field(..., description="Références produits")
    gencode: Union[str, List[str]] = Field(..., description="Gencode/EAN (peut être un string ou une liste de strings)")
    nombre_references: int = Field(..., description="Nombre de références")
    numero_serie: str = Field(..., description="Numéro de série")
    
    # Facture (4 champs)
    detail_prix: Union[float, List[float]] = Field(..., description="Détail des prix (peut être un float ou une liste de floats)")
    montant_total: float = Field(..., description="Montant total")
    numero_facture: Optional[str] = Field(None, description="Numéro de facture")
    date_achat: Optional[str] = Field(None, description="Date d'achat")
    
    @validator('date_achat', 'date_naissance')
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
# SPEEDY - Pneumatiques (30 champs)
# ============================================================

class SpeedyDocumentExtraction(BaseModel):
    """Schéma d'extraction pour la campagne Speedy (pneumatiques)"""
    
    # Informations personnelles (5 champs)
    civilite: str = Field(..., description="Civilité")
    prenom: str = Field(..., description="Prénom")
    nom: str = Field(..., description="Nom")
    telephone: Optional[str] = Field(None, description="Téléphone")
    email: Optional[str] = Field(None, description="Email")
    date_naissance: Optional[str] = Field(None, description="Date/année de naissance")
    
    # Adresse (5 champs)
    adresse: str = Field(..., description="Adresse")
    complement_adresse: Optional[str] = Field(None, description="Complément d'adresse")
    code_postal: Union[str, int] = Field(..., description="Code postal")
    ville: str = Field(..., description="Ville")
    pays: str = Field(..., description="Pays")
    
    # Point de vente (4 champs)
    enseigne: str = Field(..., description="Enseigne")
    point_vente: str = Field(..., description="Point de vente")
    code_postal_pdv: Union[str, int] = Field(..., description="Code postal point de vente")
    ville_pdv: str = Field(..., description="Ville point de vente")
    
    # Produits (5 champs)
    references: str = Field(..., description="Références produits")
    gencode: Union[str, List[str]] = Field(..., description="Gencode/EAN (peut être un string ou une liste de strings)")
    nombre_references: int = Field(..., description="Nombre de références")
    numero_serie: str = Field(..., description="Numéro de série")
    profil_pneumatiques: str = Field(..., description="Profil des pneumatiques")
    
    # Facture (2 champs)
    numero_facture: Optional[str] = Field(None, description="Numéro de facture")
    date_achat: Optional[str] = Field(None, description="Date d'achat")
    
    @validator('references', pre=True)
    def convert_references_list_to_string(cls, v):
        """Convertit une liste de références en chaîne séparée par des virgules"""
        if v is None:
            return None
        if isinstance(v, list):
            # Joindre les éléments de la liste avec des virgules
            return ', '.join([str(item).strip() for item in v if item is not None and str(item).strip()])
        return str(v) if v else None
    
    @validator('date_achat', 'date_naissance')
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
# VILEDA - Produits ménagers (28 champs)
# ============================================================

class ViledaDocumentExtraction(BaseModel):
    """Schéma d'extraction pour la campagne Vileda (produits ménagers)"""
    
    # Informations personnelles (3 champs)
    civilite: str = Field(..., description="Civilité")
    prenom: str = Field(..., description="Prénom")
    nom: str = Field(..., description="Nom")
    email: Optional[str] = Field(None, description="Email")
    
    # Adresse (5 champs)
    adresse: str = Field(..., description="Adresse")
    complement_adresse: Optional[str] = Field(None, description="Complément d'adresse")
    code_postal: Union[str, int] = Field(..., description="Code postal")
    ville: str = Field(..., description="Ville")
    pays: str = Field(..., description="Pays")
    
    # Point de vente (1 champ)
    enseigne: str = Field(..., description="Enseigne")
    
    # Produits (4 champs)
    references: str = Field(..., description="Références produits")
    gencode: Union[str, List[str]] = Field(..., description="Gencode/EAN - Code-barres extrait du document de la colonne 'Le code-barres original découpé sur l'emballage du produit acheté' (peut être un string ou une liste de strings)")
    nombre_references: int = Field(..., description="Nombre de références")
    
    # Facture (3 champs)
    detail_prix: Union[float, List[float]] = Field(..., description="Détail des prix (peut être un float ou une liste de floats)")
    numero_facture: Optional[str] = Field(None, description="Numéro de facture")
    date_achat: Optional[str] = Field(None, description="Date d'achat")
    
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
# WEBER - Barbecues (26 champs)
# ============================================================

class WeberDocumentExtraction(BaseModel):
    """Schéma d'extraction pour la campagne Weber (barbecues)"""
    
    # Informations personnelles (2 champs)
    prenom: str = Field(..., description="Prénom")
    nom: str = Field(..., description="Nom")
    email: Optional[str] = Field(None, description="Email")
    
    # Adresse (4 champs)
    adresse: str = Field(..., description="Adresse")
    complement_adresse: Optional[str] = Field(None, description="Complément d'adresse")
    ville: str = Field(..., description="Ville")
    pays: str = Field(..., description="Pays")
    
    # Point de vente (1 champ)
    enseigne: str = Field(..., description="Enseigne")
    
    # Produits (3 champs)
    references: str = Field(..., description="Références produits")
    gencode: Union[str, List[str]] = Field(..., description="Gencode/EAN (peut être un string ou une liste de strings)")
    numero_serie: str = Field(..., description="Numéro de série")
    
    # Facture (2 champs)
    numero_facture: Optional[str] = Field(None, description="Numéro de facture")
    date_achat: Optional[str] = Field(None, description="Date d'achat")
    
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

SCHEMA_MAPPING = {
    'BekoDocumentExtraction': BekoDocumentExtraction,
    'NathanDocumentExtraction': NathanDocumentExtraction,
    'SpeedyDocumentExtraction': SpeedyDocumentExtraction,
    'ViledaDocumentExtraction': ViledaDocumentExtraction,
    'WeberDocumentExtraction': WeberDocumentExtraction,
}


def get_schema_class(schema_name: str):
    """
    Retourne la classe Pydantic correspondant au nom.
    
    Args:
        schema_name: Nom du schéma (ex: 'BekoDocumentExtraction')
        
    Returns:
        Classe Pydantic
        
    Raises:
        ValueError: Si le schéma n'existe pas
    """
    if schema_name not in SCHEMA_MAPPING:
        available = ', '.join(SCHEMA_MAPPING.keys())
        raise ValueError(
            f"Schéma '{schema_name}' inconnu. "
            f"Schémas disponibles: {available}"
        )
    
    return SCHEMA_MAPPING[schema_name]