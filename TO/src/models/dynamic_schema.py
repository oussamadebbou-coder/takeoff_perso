"""
Génération dynamique de schémas Pydantic basés sur les FieldDef de l'API
"""

import logging
from typing import Dict, Any, Optional, List, Union, Literal
from pydantic import BaseModel, Field, create_model
from app.schemas import FieldDef, DocDef

logger = logging.getLogger(__name__)


def create_dynamic_schema(fields: List[FieldDef], schema_name: str = "DynamicExtraction") -> type[BaseModel]:
    """
    Crée un schéma Pydantic dynamique à partir d'une liste de FieldDef
    
    Args:
        fields: Liste de FieldDef définissant les champs à extraire
        schema_name: Nom de la classe de schéma à créer
        
    Returns:
        Classe de schéma Pydantic dynamique
    """
    field_definitions = {}
    field_annotations = {}
    
    for field_def in fields:
        field_name = field_def.field
        field_type = field_def.type
        
        # Déterminer le type Python approprié
        if field_type == "string":
            python_type = Optional[str]
        elif field_type == "number":
            python_type = Optional[float]
        elif field_type == "integer":
            python_type = Optional[int]
        elif field_type == "date":
            python_type = Optional[str]  # Dates en string pour l'instant
        elif field_type == "email":
            python_type = Optional[str]
        elif field_type == "name":
            python_type = Optional[str]
        elif field_type == "boolean":
            python_type = Optional[bool]
        elif field_type == "object":
            python_type = Optional[Dict[str, Any]]
        elif field_type == "array":
            python_type = Optional[List[Any]]
        else:
            python_type = Optional[str]
        
        # Tous les champs sont optionnels par défaut (None si absents)
        
        # Créer la définition du champ avec Field
        field_definitions[field_name] = (
            python_type,
            Field(
                default=None,
                description=f"Champ {field_name} de type {field_type}"
            )
        )
        field_annotations[field_name] = python_type
    
    # Créer le modèle dynamique
    DynamicModel = create_model(
        schema_name,
        __base__=BaseModel,
        **field_definitions
    )
    
    # Ajouter les annotations de type
    DynamicModel.__annotations__ = field_annotations
    
    logger.info(f"Schéma dynamique créé: {schema_name} avec {len(fields)} champs")
    
    return DynamicModel


def create_schema_from_doc_def(doc_def: DocDef, schema_name: Optional[str] = None) -> type[BaseModel]:
    """
    Crée un schéma Pydantic dynamique à partir d'un DocDef
    
    Args:
        doc_def: DocDef contenant la définition du document
        schema_name: Nom optionnel pour le schéma (sinon basé sur doc_def.doc)
        
    Returns:
        Classe de schéma Pydantic dynamique
    """
    if schema_name is None:
        schema_name = f"{doc_def.doc}Extraction"
    
    return create_dynamic_schema(doc_def.fields, schema_name)

