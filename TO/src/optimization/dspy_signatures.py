"""
Signatures DSPy pour l'extraction multi-campagne
Définit la structure d'entrée/sortie pour l'optimisation DSPy
Supporte toutes les campagnes (Beko, Nathan, Speedy, Vileda, Weber)
"""

import sys

# Workaround pour Python 3.13 : module cgi supprimé mais utilisé par litellm
if sys.version_info >= (3, 13):
    import email.message
    class cgi:
        @staticmethod
        def parse_header(s):
            """Workaround pour parse_header supprimé dans Python 3.13"""
            return email.message.parse_header(s)
    if 'cgi' not in sys.modules:
        sys.modules['cgi'] = cgi

import dspy
from typing import Optional, Dict, Any, List
from src.common.pydantic_schemas import get_schema_class
from src.common.campaign_config import get_campaign_config


class BekoExtractionSignature(dspy.Signature):
    """
    Signature pour l'extraction des 24 champs Beko depuis un document commercial.
    
    DSPy utilisera cette signature pour optimiser le prompt automatiquement.
    """
    
    # Input
    document_image = dspy.InputField(
        desc="Image du document commercial (facture/ticket de caisse) encodée en base64"
    )
    
    context = dspy.InputField(
        desc="Contexte additionnel sur le document (type, nombre de pages, etc.)",
        default=""
    )
    
    # Outputs - 24 champs Beko
    # Informations personnelles (7 champs)
    civilite = dspy.OutputField(
        desc="Civilité du client (M., Mme, Mlle, etc.)",
        default=None
    )
    
    prenom = dspy.OutputField(
        desc="Prénom du client",
        default=None
    )
    
    nom = dspy.OutputField(
        desc="Nom de famille du client",
        default=None
    )
    
    raison_sociale = dspy.OutputField(
        desc="Raison sociale (nom de l'entreprise si client professionnel)",
        default=None
    )
    
    telephone = dspy.OutputField(
        desc="Numéro de téléphone du client",
        default=None
    )
    
    email = dspy.OutputField(
        desc="Adresse email du client",
        default=None
    )
    
    date_naissance = dspy.OutputField(
        desc="Date de naissance du client (format YYYY-MM-DD)",
        default=None
    )
    
    # Adresse client (5 champs)
    adresse = dspy.OutputField(
        desc="Adresse complète du client (numéro et rue)",
        default=None
    )
    
    complement_adresse = dspy.OutputField(
        desc="Complément d'adresse (appartement, bâtiment, etc.)",
        default=None
    )
    
    code_postal = dspy.OutputField(
        desc="Code postal du client",
        default=None
    )
    
    ville = dspy.OutputField(
        desc="Ville du client",
        default=None
    )
    
    pays = dspy.OutputField(
        desc="Pays du client",
        default=None
    )
    
    # Informations bancaires (1 champ)
    iban = dspy.OutputField(
        desc="IBAN du client (format international)",
        default=None
    )
    
    # Point de vente (4 champs)
    enseigne = dspy.OutputField(
        desc="Nom de l'enseigne commerciale (magasin)",
        default=None
    )
    
    point_vente = dspy.OutputField(
        desc="Nom ou identifiant du point de vente spécifique",
        default=None
    )
    
    code_postal_pdv = dspy.OutputField(
        desc="Code postal du point de vente",
        default=None
    )
    
    ville_pdv = dspy.OutputField(
        desc="Ville du point de vente",
        default=None
    )
    
    # Informations facture (4 champs)
    numero_facture = dspy.OutputField(
        desc="Numéro de facture ou numéro de ticket de caisse",
        default=None
    )
    
    date_achat = dspy.OutputField(
        desc="Date d'achat (format YYYY-MM-DD)",
        default=None
    )
    
    montant_total = dspy.OutputField(
        desc="Montant total de la facture (en euros, format float)",
        default=None
    )
    
    montant_eligible = dspy.OutputField(
        desc="Montant éligible à l'offre promotionnelle (en euros, format float)",
        default=None
    )
    
    # Informations produits (3 champs)
    references = dspy.OutputField(
        desc="Références des produits Beko achetés (séparées par des virgules si plusieurs)",
        default=None
    )
    
    gencode = dspy.OutputField(
        desc="Code-barres EAN/Gencode du produit",
        default=None
    )
    
    numero_serie = dspy.OutputField(
        desc="Numéro de série du produit Beko",
        default=None
    )


class BekoExtractionModule(dspy.Module):
    """
    Module DSPy qui encapsule la logique d'extraction.
    Utilisé pour l'optimisation avec BootstrapFewShot.
    """
    
    def __init__(self):
        super().__init__()
        # ChainOfThought améliore le raisonnement du modèle
        self.extractor = dspy.ChainOfThought(BekoExtractionSignature)
    
    def forward(self, document_image: str, context: str = ""):
        """
        Exécute l'extraction sur une image de document.
        
        Args:
            document_image: Image encodée en base64
            context: Contexte additionnel (optionnel)
        
        Returns:
            Prediction DSPy contenant les 24 champs extraits
        """
        prediction = self.extractor(
            document_image=document_image,
            context=context
        )
        
        return prediction


def create_campaign_signature(campaign_name: str) -> type:
    """
    Génère dynamiquement une signature DSPy depuis le schéma Pydantic de la campagne.
    
    Args:
        campaign_name: Nom de la campagne (beko, nathan, speedy, vileda, weber)
    
    Returns:
        Classe de signature DSPy dynamiquement générée
    """
    # Récupérer le schéma Pydantic de la campagne
    campaign_config = get_campaign_config(campaign_name)
    schema_class_name = campaign_config['schema_class']
    schema_class = get_schema_class(schema_class_name)
    
    # Construire le dictionnaire de champs pour la signature
    signature_fields = {
        # Inputs communs
        'document_image': dspy.InputField(
            desc="Image du document commercial (facture/ticket de caisse) encodée en base64"
        ),
        'context': dspy.InputField(
            desc="Contexte additionnel sur le document (type, nombre de pages, etc.)",
            default=""
        ),
        'campaign_id': dspy.InputField(
            desc="Identifiant de la campagne pour adapter l'extraction",
            default=campaign_name
        )
    }
    
    # Ajouter tous les champs du schéma Pydantic comme OutputFields
    for field_name, field_info in schema_class.model_fields.items():
        # Récupérer la description du champ (si disponible)
        description = field_info.description or f"Champ {field_name}"
        
        signature_fields[field_name] = dspy.OutputField(
            desc=description,
            default=None
        )
    
    # Créer dynamiquement la classe de signature
    signature_class_name = f"{campaign_name.capitalize()}ExtractionSignature"
    signature_class = type(
        signature_class_name,
        (dspy.Signature,),
        signature_fields
    )
    
    return signature_class


def create_unified_signature(campaign_names: List[str] = None) -> type:
    """
    Crée une signature DSPy unifiée avec tous les champs de toutes les campagnes.
    Permet d'entraîner un modèle unique multi-campagnes.
    
    Args:
        campaign_names: Liste des campagnes à inclure (None = toutes les campagnes)
    
    Returns:
        Classe de signature DSPy unifiée
    """
    from src.common.campaign_config import list_campaigns
    
    if campaign_names is None:
        campaign_names = list_campaigns()
    
    # Collecter tous les champs uniques de toutes les campagnes
    all_fields = {}
    all_descriptions = {}
    
    for campaign_name in campaign_names:
        campaign_config = get_campaign_config(campaign_name)
        schema_class_name = campaign_config['schema_class']
        schema_class = get_schema_class(schema_class_name)
        
        # Ajouter tous les champs de cette campagne
        for field_name, field_info in schema_class.model_fields.items():
            if field_name not in all_fields:
                description = field_info.description or f"Champ {field_name}"
                all_fields[field_name] = field_info
                all_descriptions[field_name] = description
    
    # Construire le dictionnaire de champs pour la signature unifiée
    signature_fields = {
        # Inputs communs
        'document_image': dspy.InputField(
            desc="Image du document commercial (facture/ticket de caisse/code-barres) encodée en base64"
        ),
        'context': dspy.InputField(
            desc="Contexte additionnel sur le document (type, nombre de pages, etc.)",
            default=""
        ),
        'campaign_id': dspy.InputField(
            desc="Identifiant de la campagne (beko, nathan, speedy, vileda, weber) pour adapter l'extraction",
            default=""
        )
    }
    
    # Ajouter tous les champs uniques comme OutputFields
    for field_name, field_info in all_fields.items():
        description = all_descriptions[field_name]
        # Ajouter note si champ spécifique à certaines campagnes
        campaigns_with_field = [
            c for c in campaign_names
            if hasattr(get_schema_class(get_campaign_config(c)['schema_class']), 'model_fields')
            and field_name in get_schema_class(get_campaign_config(c)['schema_class']).model_fields
        ]
        if len(campaigns_with_field) < len(campaign_names):
            description += f" (champ spécifique: {', '.join(campaigns_with_field)})"
        
        signature_fields[field_name] = dspy.OutputField(
            desc=description,
            default=None
        )
    
    # Créer dynamiquement la classe de signature unifiée
    signature_class = type(
        "UnifiedExtractionSignature",
        (dspy.Signature,),
        signature_fields
    )
    
    return signature_class


def create_unified_module(campaign_names: List[str] = None) -> type:
    """
    Crée un module DSPy unifié pour plusieurs campagnes.
    
    Args:
        campaign_names: Liste des campagnes à inclure (None = toutes les campagnes)
    
    Returns:
        Classe de module DSPy unifiée
    """
    signature_class = create_unified_signature(campaign_names)
    
    class UnifiedExtractionModule(dspy.Module):
        """
        Module DSPy unifié qui gère toutes les campagnes.
        Utilisé pour l'optimisation multi-campagnes avec BootstrapFewShot.
        """
        
        def __init__(self):
            super().__init__()
            # ChainOfThought améliore le raisonnement du modèle
            self.extractor = dspy.ChainOfThought(signature_class)
        
        def forward(self, document_image: str, context: str = "", campaign_id: str = None):
            """
            Exécute l'extraction sur une image de document.
            
            Args:
                document_image: Image encodée en base64
                context: Contexte additionnel (optionnel)
                campaign_id: Identifiant de la campagne (obligatoire pour module unifié)
            
            Returns:
                Prediction DSPy contenant les champs extraits
            """
            if campaign_id is None:
                raise ValueError("campaign_id est obligatoire pour le module unifié")
            
            prediction = self.extractor(
                document_image=document_image,
                context=context,
                campaign_id=campaign_id
            )
            
            return prediction
    
    return UnifiedExtractionModule


def create_campaign_module(campaign_name: str) -> type:
    """
    Crée un module DSPy pour une campagne spécifique.
    
    Args:
        campaign_name: Nom de la campagne
    
    Returns:
        Classe de module DSPy
    """
    signature_class = create_campaign_signature(campaign_name)
    
    class CampaignExtractionModule(dspy.Module):
        """
        Module DSPy qui encapsule la logique d'extraction pour une campagne.
        Utilisé pour l'optimisation avec BootstrapFewShot.
        """
        
        def __init__(self):
            super().__init__()
            # ChainOfThought améliore le raisonnement du modèle
            self.extractor = dspy.ChainOfThought(signature_class)
        
        def forward(self, document_image: str, context: str = "", campaign_id: str = None):
            """
            Exécute l'extraction sur une image de document.
            
            Args:
                document_image: Image encodée en base64
                context: Contexte additionnel (optionnel)
                campaign_id: Identifiant de la campagne (optionnel)
            
            Returns:
                Prediction DSPy contenant les champs extraits
            """
            if campaign_id is None:
                campaign_id = campaign_name
            
            prediction = self.extractor(
                document_image=document_image,
                context=context,
                campaign_id=campaign_id
            )
            
            return prediction
    
    # Renommer la classe pour la distinguer
    CampaignExtractionModule.__name__ = f"{campaign_name.capitalize()}ExtractionModule"
    
    return CampaignExtractionModule


def create_training_example(document_data: dict, ground_truth: dict, campaign_name: str = None) -> dspy.Example:
    """
    Crée un exemple d'entraînement DSPy depuis un document et sa vérité terrain.
    Version générique qui supporte toutes les campagnes.
    
    Args:
        document_data: Données du document (image_base64, context, etc.)
        ground_truth: Vérité terrain (tous les champs du schéma de la campagne)
        campaign_name: Nom de la campagne (optionnel, déduit depuis ground_truth si absent)
    
    Returns:
        dspy.Example pour l'optimisation
    """
    # Déterminer la campagne si non fournie
    if campaign_name is None:
        campaign_name = document_data.get('campaign_name', 'beko')
    
    # Récupérer le schéma Pydantic pour connaître tous les champs
    campaign_config = get_campaign_config(campaign_name)
    schema_class_name = campaign_config['schema_class']
    schema_class = get_schema_class(schema_class_name)
    
    # Construire l'exemple avec tous les champs du schéma
    example_dict = {
        'document_image': document_data.get('image_base64', ''),
        'context': document_data.get('context', f"Document commercial - campagne {campaign_name}"),
        'campaign_id': campaign_name
    }
    
    # Ajouter tous les champs de ground_truth
    for field_name in schema_class.model_fields.keys():
        example_dict[field_name] = ground_truth.get(field_name)
    
    # Créer l'exemple DSPy
    example = dspy.Example(**example_dict)
    
    # Marquer les champs comme inputs pour l'optimisation
    example = example.with_inputs('document_image', 'context', 'campaign_id')
    
    return example