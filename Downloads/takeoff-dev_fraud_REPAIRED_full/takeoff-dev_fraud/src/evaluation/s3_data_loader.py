"""
Chargeur de données depuis S3 pour les évaluations Onyxia
"""

import os
import logging
from pathlib import Path
from typing import List, Dict, Optional
import pandas as pd

from src.common.s3_utils import S3DocumentLoader, get_s3_loader_from_env

logger = logging.getLogger(__name__)


def load_all_documents_from_csv_s3(
    df: pd.DataFrame,
    campaign_config: dict,
    campaign_name: str,
    s3_loader: Optional[S3DocumentLoader],
    logger: logging.Logger,
    cache_dir: Optional[Path] = None
) -> List[Dict]:
    """
    Charge tous les documents depuis S3 selon les colonnes configurées dans le CSV.
    
    Args:
        df: DataFrame du CSV
        campaign_config: Configuration de la campagne
        campaign_name: Nom de la campagne
        s3_loader: Chargeur S3 (None si fichiers locaux)
        logger: Logger
        cache_dir: Répertoire pour cache local (optionnel)
    
    Returns:
        Liste de dictionnaires avec document_id, file_paths, ground_truth, etc.
    """
    eval_data = []
    
    # Récupérer les colonnes de documents configurées
    document_columns = campaign_config.get('document_columns', [])
    
    if not document_columns:
        logger.warning("⚠️  'document_columns' non configuré, utilisation de 'image_column' uniquement")
        document_columns = [campaign_config.get('image_column')]
    
    logger.info(f"📋 Colonnes de documents à analyser: {document_columns}")
    
    # Vérifier que les colonnes existent dans le CSV
    missing_columns = [col for col in document_columns if col not in df.columns]
    if missing_columns:
        logger.warning(f"⚠️  Colonnes manquantes dans le CSV: {missing_columns}")
        document_columns = [col for col in document_columns if col in df.columns]
    
    if not document_columns:
        logger.error("❌ Aucune colonne de document trouvée dans le CSV")
        return []
    
    # Créer le répertoire de cache si nécessaire
    if cache_dir:
        cache_dir.mkdir(parents=True, exist_ok=True)
        logger.info(f"📦 Cache local activé: {cache_dir}")
    
    for idx, row in df.iterrows():
        all_file_paths = []
        document_types = []
        
        for doc_column in document_columns:
            filenames = row.get(doc_column)
            
            if pd.isna(filenames) or str(filenames).strip() == '':
                continue
            
            filename_list = str(filenames).split(',')
            
            for filename in filename_list:
                filename = filename.strip()
                if not filename:
                    continue
                
                # Charger depuis S3 ou local
                if s3_loader:
                    # Télécharger depuis S3
                    try:
                        if cache_dir:
                            # Utiliser le cache
                            cached_path = cache_dir / filename
                            if cached_path.exists():
                                file_path = str(cached_path)
                                logger.debug(f"✓ Utilisation cache: {filename}")
                            else:
                                # Télécharger et mettre en cache
                                s3_loader.download_to_local(
                                    filename=filename,
                                    campaign=campaign_name,
                                    local_path=cached_path
                                )
                                file_path = str(cached_path)
                                logger.debug(f"✓ Téléchargé depuis S3: {filename}")
                        else:
                            # Télécharger directement sans cache
                            temp_path = s3_loader.download_to_local(
                                filename=filename,
                                campaign=campaign_name
                            )
                            file_path = str(temp_path)
                            logger.debug(f"✓ Téléchargé depuis S3 (temp): {filename}")
                        
                        all_file_paths.append(file_path)
                        
                        # Déterminer le type de document
                        if 'facture' in doc_column.lower() or 'ticket' in doc_column.lower():
                            document_types.append('facture')
                        elif 'serie' in doc_column.lower() or 'numéro' in doc_column.lower():
                            document_types.append('numero_serie')
                        elif 'barres' in doc_column.lower() or 'code-barres' in doc_column.lower():
                            document_types.append('code_barres')
                        else:
                            document_types.append('autre')
                    
                    except Exception as e:
                        logger.warning(f"⚠️  Erreur téléchargement S3 {filename}: {e}")
                        continue
                
                else:
                    # Utiliser le système de fichiers local
                    uploads_dir = Path('data/uploads') / campaign_name
                    file_path_obj = uploads_dir / filename
                    
                    if file_path_obj.exists():
                        all_file_paths.append(str(file_path_obj))
                        if 'facture' in doc_column.lower():
                            document_types.append('facture')
                        elif 'serie' in doc_column.lower():
                            document_types.append('numero_serie')
                        elif 'barres' in doc_column.lower():
                            document_types.append('code_barres')
                        else:
                            document_types.append('autre')
                        logger.debug(f"✓ Document trouvé localement: {filename}")
                    else:
                        logger.warning(f"⚠️  Fichier introuvable: {file_path_obj}")
        
        if not all_file_paths:
            logger.debug(f"⚠️  Aucun document trouvé pour la ligne {idx}, ignorée")
            continue
        
        # Créer le ground truth
        from src.common.campaign_config import get_csv_to_schema_mapping
        csv_to_schema = get_csv_to_schema_mapping(campaign_name)
        from src.common.pydantic_schemas import get_schema_class
        schema_class = get_schema_class(campaign_config['schema_class'])
        
        ground_truth = {}
        for field in schema_class.model_fields.keys():
            ground_truth[field] = None
        
        for csv_column, schema_field in csv_to_schema.items():
            if csv_column in df.columns:
                value = row[csv_column]
                if pd.isna(value) or value == '' or str(value).lower() == 'nan':
                    cleaned_value = None
                else:
                    cleaned = str(value).strip()
                    if cleaned.endswith('.0') and cleaned[:-2].isdigit():
                        cleaned = cleaned[:-2]
                    if schema_field in ['montant_total', 'montant_eligible', 'detail_prix']:
                        try:
                            cleaned_value = float(cleaned.replace(',', '.'))
                        except (ValueError, AttributeError):
                            cleaned_value = cleaned
                    else:
                        cleaned_value = cleaned
                
                ground_truth[schema_field] = cleaned_value
        
        # Déterminer le type de source
        source_type = 'Unknown'
        if all_file_paths:
            first_file = Path(all_file_paths[0])
            if first_file.suffix.lower() == '.pdf':
                source_type = 'PDF'
            elif first_file.suffix.lower() in ['.jpg', '.jpeg', '.png', '.webp']:
                source_type = 'Image'
        
        eval_data.append({
            'document_id': f"{campaign_name}_part_{idx}",
            'png_paths': all_file_paths,
            'ground_truth': ground_truth,
            'source_type': source_type,
            'document_types': document_types,
            'num_documents': len(all_file_paths)
        })
    
    logger.info(f"✓ {len(eval_data)} participations avec {sum(len(e['png_paths']) for e in eval_data)} document(s) au total")
    
    return eval_data

