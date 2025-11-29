"""
Charge les documents par colonne séparément pour évaluation individuelle
Permet d'évaluer chaque type de document (facture, numéro de série, etc.) indépendamment
"""

import logging
import pandas as pd
from pathlib import Path
from typing import List, Dict, Optional, Set, Any
from src.common.campaign_config import get_campaign_config, get_csv_to_schema_mapping

logger = logging.getLogger(__name__)


def get_expected_fields_for_document_type(
    document_type: str,
    document_column: str,
    campaign_name: str,
    schema_class: Any
) -> Set[str]:
    """
    Détermine quels champs du schéma sont attendus pour un type de document donné.
    
    Args:
        document_type: Type de document (facture, numero_serie, code_barres, etc.)
        document_column: Nom de la colonne CSV source
        campaign_name: Nom de la campagne
        schema_class: Classe de schéma Pydantic
    
    Returns:
        Set des noms de champs attendus pour ce type de document
    """
    # Mapping par type de document et campagne
    # Format: {campaign_name: {document_type: [liste des champs attendus]}}
    expected_fields_mapping = {
        'beko': {
            'facture': {
                # Facture doit extraire tous les champs SAUF numero_serie
                # (numero_serie est extrait uniquement depuis la colonne "Numéro de série")
                'exclude': ['numero_serie']
            },
            'numero_serie': {
                # Numéro de série doit extraire UNIQUEMENT numero_serie
                'include': ['numero_serie']
            },
            'photo_appareil': {
                # Photo appareil n'extrait généralement rien (ou très peu)
                'include': []
            }
        },
        'nathan': {
            'facture': {
                # Facture doit extraire tous les champs SAUF gencode (extrait du document code-barres)
                # facture_filename est une métadonnée (nom de fichier du CSV), incluse dans le ground truth mais pas extraite
                'exclude': ['gencode']
            },
            'code_barres': {
                # La colonne "Le code-barres original découpé sur l'emballage du produit acheté" 
                # contient le nom du fichier image. Cette image contient le code-barres que le modèle doit extraire.
                # Le modèle doit extraire UNIQUEMENT gencode (le numéro du code-barres) de cette image.
                # code_barre_emballage_filename est une métadonnée (nom de fichier du CSV), incluse dans le ground truth mais pas extraite
                'include': ['gencode', 'code_barre_emballage_filename']
            }
        },
        'speedy': {
            'facture': {
                # Facture doit extraire tous les champs SAUF ceux extraits de la carte grise
                # (date_naissance peut être dans la facture ou la carte grise, on l'exclut de la facture pour éviter doublon)
                'exclude': []  # La facture peut extraire tous les champs, y compris date_naissance si présent
            },
            'carte_grise': {
                # Carte grise peut extraire : date_naissance, prenom, nom, adresse, code_postal, ville
                # (selon FIELD_TO_DOCUMENT_SOURCE dans campaign_config.py)
                'include': ['date_naissance', 'prenom', 'nom', 'adresse', 'code_postal', 'ville']
            }
        },
        'vileda': {
            'facture': {
                # Facture doit extraire tous les champs SAUF gencode (extrait du document code-barres)
                # facture_filename est une métadonnée (nom de fichier du CSV), incluse dans le ground truth mais pas extraite
                'exclude': ['gencode']
            },
            'code_barres': {
                # La colonne "Le code-barres original découpé sur l'emballage du produit acheté" 
                # contient le nom du fichier image. Cette image contient le code-barres que le modèle doit extraire.
                # Le modèle doit extraire UNIQUEMENT gencode (le numéro du code-barres) de cette image.
                # code_barre_emballage_filename est une métadonnée (nom de fichier du CSV), incluse dans le ground truth mais pas extraite
                'include': ['gencode', 'code_barre_emballage_filename']
            }
        },
        'weber': {
            'facture': {
                # Facture doit extraire tous les champs SAUF gencode (extrait du document code-barres)
                # facture_filename est une métadonnée (nom de fichier du CSV), incluse dans le ground truth mais pas extraite
                'exclude': ['gencode']
            },
            'code_barres': {
                # La colonne "Le code-barres original découpé sur l'emballage du produit acheté" 
                # contient le nom du fichier image. Cette image contient le code-barres que le modèle doit extraire.
                # Le modèle doit extraire UNIQUEMENT gencode (le numéro du code-barres) de cette image.
                # code_barre_emballage_filename est une métadonnée (nom de fichier du CSV), incluse dans le ground truth mais pas extraite
                'include': ['gencode', 'code_barre_emballage_filename']
            }
        }
    }
    
    # Obtenir tous les champs du schéma
    all_fields = set(schema_class.model_fields.keys()) if hasattr(schema_class, 'model_fields') else set()
    
    # Récupérer la configuration pour cette campagne et ce type de document
    campaign_mapping = expected_fields_mapping.get(campaign_name, {})
    doc_mapping = campaign_mapping.get(document_type, {})
    
    if 'include' in doc_mapping:
        # Mode include : seulement les champs listés
        expected_fields = set(doc_mapping['include'])
    elif 'exclude' in doc_mapping:
        # Mode exclude : tous les champs sauf ceux listés
        expected_fields = all_fields - set(doc_mapping['exclude'])
    else:
        # Par défaut : tous les champs (comportement actuel)
        expected_fields = all_fields
    
    logger.debug(f"Champs attendus pour {document_type} ({campaign_name}): {len(expected_fields)} champs")
    return expected_fields


def create_partial_ground_truth(
    full_ground_truth: Dict,
    document_type: str,
    document_column: str,
    campaign_name: str,
    schema_class: Any
) -> Dict:
    """
    Crée un ground truth partiel contenant uniquement les champs attendus pour ce type de document.
    
    Args:
        full_ground_truth: Ground truth complet de la participation
        document_type: Type de document (facture, numero_serie, etc.)
        document_column: Nom de la colonne CSV source
        campaign_name: Nom de la campagne
        schema_class: Classe de schéma Pydantic
    
    Returns:
        Ground truth partiel avec seulement les champs attendus pour ce type de document
    """
    # Obtenir les champs attendus pour ce type de document
    expected_fields = get_expected_fields_for_document_type(
        document_type,
        document_column,
        campaign_name,
        schema_class
    )
    
    # Créer le ground truth partiel
    partial_ground_truth = {}
    
    # Initialiser tous les champs à None
    all_fields = set(schema_class.model_fields.keys()) if hasattr(schema_class, 'model_fields') else set(full_ground_truth.keys())
    for field in all_fields:
        partial_ground_truth[field] = None
    
    # Remplir seulement les champs attendus avec les valeurs du ground truth complet
    for field in expected_fields:
        if field in full_ground_truth:
            partial_ground_truth[field] = full_ground_truth[field]
    
    logger.debug(f"Ground truth partiel créé pour {document_type}: {len(expected_fields)} champs attendus sur {len(all_fields)} total")
    
    return partial_ground_truth


def load_documents_by_column(
    df: pd.DataFrame,
    campaign_config: dict,
    uploads_dir: Path,
    campaign_name: str,
    logger: logging.Logger
) -> List[Dict]:
    """
    Charge les documents en créant un DocumentInfo par colonne/document.
    Chaque document est traité et évalué séparément.
    
    Args:
        df: DataFrame du CSV
        campaign_config: Configuration de la campagne
        uploads_dir: Répertoire contenant les fichiers uploadés
        campaign_name: Nom de la campagne
        logger: Logger
    
    Returns:
        Liste de dictionnaires, un par document (pas par participation)
        Chaque dict contient:
        - document_id: ID unique du document (ex: "beko_part_0_facture_0")
        - png_paths: Liste avec un seul fichier
        - ground_truth: Ground truth complet (même pour tous les documents d'une participation)
        - source_type: Type de source (PDF, Image, etc.)
        - document_type: Type de document (facture, numero_serie, etc.)
        - document_column: Nom de la colonne CSV source
        - participation_id: ID de la participation parente
    """
    eval_data = []
    
    # Supprimer la colonne "Unnamed: 0" si elle existe (générée par pandas lors de la sauvegarde avec index)
    if 'Unnamed: 0' in df.columns:
        df = df.drop(columns=['Unnamed: 0'])
        logger.debug("✓ Colonne 'Unnamed: 0' supprimée dans load_documents_by_column")
    
    # Récupérer les colonnes de documents configurées
    document_columns = campaign_config.get('document_columns', [])
    
    # Si document_columns n'est pas configuré, utiliser image_column par défaut
    if not document_columns:
        logger.warning("⚠️  'document_columns' non configuré, utilisation de 'image_column' uniquement")
        document_columns = [campaign_config.get('image_column')]
    
    logger.info(f"📋 Colonnes de documents à analyser séparément: {document_columns}")
    
    # Normaliser les noms de colonnes du CSV (apostrophes, espaces, etc.)
    # pour éviter les problèmes de correspondance
    def normalize_column_name(name):
        """Normalise un nom de colonne pour la correspondance"""
        if pd.isna(name):
            return name
        name = str(name)
        # Normaliser les apostrophes (différents types : droite, courbe gauche, courbe droite, typographique)
        # Unicode: 39 ('), 8216 ('), 8217 ('), 8218 (‚), 8219 ('), 8242 (′)
        name = name.replace("'", "'")  # Apostrophe courbe droite (8217) → droite (39)
        name = name.replace("'", "'")   # Apostrophe courbe gauche (8216) → droite (39)
        name = name.replace("'", "'")  # Apostrophe typographique (8219) → droite (39)
        name = name.replace("‚", "'")  # Virgule apostrophe (8218) → droite (39)
        name = name.replace("′", "'")   # Prime (8242) → droite (39)
        # Normaliser les guillemets
        name = name.replace('"', '"').replace('"', '"')
        # Normaliser les espaces multiples
        name = ' '.join(name.split())
        return name
    
    # Créer un mapping des colonnes normalisées vers les colonnes originales
    df_columns_normalized = {normalize_column_name(col): col for col in df.columns}
    document_columns_normalized = {normalize_column_name(col): col for col in document_columns}
    
    # Remplacer les colonnes du CSV par leurs versions normalisées
    # Vérifier qu'il n'y a pas de doublons après normalisation
    normalized_cols = [normalize_column_name(col) for col in df.columns]
    has_duplicates = len(normalized_cols) != len(set(normalized_cols))
    
    if has_duplicates:
        # Il y a des doublons - garder les colonnes originales et logger un avertissement
        logger.warning("⚠️  Attention: normalisation des colonnes crée des doublons, utilisation des noms originaux")
        logger.warning(f"   Colonnes normalisées: {normalized_cols}")
        # Ne pas normaliser les colonnes du DataFrame ni document_columns si cela crée des doublons
        use_normalized = False
    else:
        df.columns = normalized_cols
        use_normalized = True
    
    # Remplacer aussi les document_columns par leurs versions normalisées (seulement si pas de doublons)
    if use_normalized:
        document_columns = [normalize_column_name(col) for col in document_columns]
    
    # Fonction de normalisation pour correspondance flexible
    def normalize_text(text):
        """Normalise un texte pour la correspondance (accents, apostrophes, espaces)"""
        if pd.isna(text):
            return text
        text = str(text).lower()
                    # Normaliser les apostrophes (différents types : droite, courbe gauche, courbe droite, typographique)
                    # Unicode: 39 ('), 8216 ('), 8217 ('), 8218 (‚), 8219 ('), 8242 (′)
                    # IMPORTANT: L'apostrophe courbe droite (8217) est très courante dans les CSV
        text = text.replace("'", "'")  # Apostrophe courbe droite (8217) → droite (39)
        text = text.replace("'", "'")  # Apostrophe courbe gauche (8216) → droite (39)
        text = text.replace("'", "'")  # Apostrophe typographique (8219) → droite (39)
        text = text.replace("‚", "'")  # Virgule apostrophe (8218) → droite (39)
        text = text.replace("′", "'")  # Prime (8242) → droite (39)
        text = text.replace('"', '"').replace('"', '"')
                    # Normaliser les accents
        text = text.replace('é', 'e').replace('è', 'e').replace('ê', 'e').replace('ë', 'e')
        text = text.replace('à', 'a').replace('â', 'a').replace('ä', 'a')
        text = text.replace('ù', 'u').replace('û', 'u').replace('ü', 'u')
        text = text.replace('ô', 'o').replace('ö', 'o')
        text = text.replace('î', 'i').replace('ï', 'i')
        text = text.replace('ç', 'c')
        # Normaliser les espaces multiples et tirets
        text = ' '.join(text.split())
        text = text.replace('-', ' ').replace('_', ' ')
        return text
                
    # Vérifier que les colonnes existent dans le CSV (après normalisation si applicable)
    # D'abord, vérifier avec correspondance exacte
    missing_columns = [col for col in document_columns if col not in df.columns]
    
    # Si des colonnes sont manquantes, essayer la correspondance flexible
    # même si use_normalized = False (pour gérer les différences d'apostrophes)
    if missing_columns:
        logger.warning(f"⚠️  Colonnes manquantes dans le CSV: {missing_columns}")
        logger.info(f"📋 Colonnes disponibles dans le CSV: {list(df.columns)}")
        
        # Essayer une correspondance flexible (gestion des accents/casse/apostrophes)
        for missing_col in missing_columns[:]:  # Copie pour éviter modification pendant itération
            matched_col = None
            
            # 1. Correspondance par normalisation de texte (gère les apostrophes différentes)
            missing_normalized = normalize_text(missing_col)
            for csv_col in df.columns:
                csv_normalized = normalize_text(csv_col)
                if missing_normalized == csv_normalized:
                    matched_col = csv_col
                    logger.info(f"✓ Colonne trouvée avec correspondance flexible (normalisation apostrophes): '{missing_col}' → '{csv_col}'")
                    break
            
            # 2. Correspondance par mots-clés pour code-barres
            if not matched_col and ('code-barres' in missing_col.lower() or 'code barres' in missing_col.lower() or 'emballage' in missing_col.lower()):
                for csv_col in df.columns:
                    csv_lower = csv_col.lower()
                    if (('code' in csv_lower and ('barre' in csv_lower or 'barres' in csv_lower)) or 
                        ('emballage' in csv_lower and ('code' in csv_lower or 'barre' in csv_lower or 'barres' in csv_lower))):
                        matched_col = csv_col
                        logger.info(f"✓ Colonne trouvée avec correspondance par mots-clés (code-barres): '{missing_col}' → '{csv_col}'")
                        break
            
            # 3. Correspondance partielle (si la colonne manquante contient des mots-clés importants)
            if not matched_col:
                missing_words = set(normalize_text(missing_col).split())
                for csv_col in df.columns:
                    csv_words = set(normalize_text(csv_col).split())
                    # Si au moins 3 mots en commun (pour éviter les faux positifs)
                    common_words = missing_words.intersection(csv_words)
                    if len(common_words) >= 3:
                        matched_col = csv_col
                        logger.info(f"✓ Colonne trouvée avec correspondance partielle ({len(common_words)} mots communs): '{missing_col}' → '{csv_col}'")
                        break
            
            # Si une correspondance a été trouvée, l'ajouter
            if matched_col:
                if matched_col not in document_columns:
                    document_columns.append(matched_col)
                    # Retirer la colonne manquante de la liste
                    if missing_col in document_columns:
                        document_columns.remove(missing_col)
                    missing_columns.remove(missing_col)
        
        if missing_columns:
            logger.warning(f"⚠️  Colonnes toujours manquantes après correspondance flexible: {missing_columns}")
    
        # Filtrer pour ne garder que les colonnes qui existent dans le DataFrame (sans doublons)
    # Utiliser les colonnes originales du CSV si use_normalized = False
    if not use_normalized:
        # Créer un mapping des colonnes normalisées vers les colonnes originales pour la correspondance
        final_document_columns = []
        for doc_col in document_columns:
            # Essayer d'abord la correspondance exacte
            if doc_col in df.columns:
                final_document_columns.append(doc_col)
            else:
                # Essayer la correspondance avec normalisation
                doc_col_normalized = normalize_text(doc_col)
                found = False
                for csv_col in df.columns:
                    csv_col_normalized = normalize_text(csv_col)
                    if doc_col_normalized == csv_col_normalized:
                        final_document_columns.append(csv_col)
                        found = True
                        break
                if not found:
                    logger.warning(f"⚠️  Colonne '{doc_col}' non trouvée même après normalisation")
        document_columns = list(dict.fromkeys(final_document_columns))
    else:
        # Si use_normalized = True, les colonnes sont déjà normalisées
        document_columns = list(dict.fromkeys([col for col in document_columns if col in df.columns]))
    
    logger.info(f"✓ Colonnes de documents finales: {document_columns}")
    
    if not document_columns:
        logger.error("❌ Aucune colonne de document trouvée dans le CSV")
        return []
    
    # Créer le mapping CSV → schéma pour le ground truth
    csv_to_schema_original = get_csv_to_schema_mapping(campaign_name)
    
    # Normaliser aussi les clés du mapping pour correspondre aux colonnes normalisées
    # (seulement si on utilise les colonnes normalisées)
    csv_to_schema = {}
    for csv_column_original, schema_field in csv_to_schema_original.items():
        if use_normalized:
            csv_column_normalized = normalize_column_name(csv_column_original)
            csv_to_schema[csv_column_normalized] = schema_field
        else:
            # Si pas de normalisation, utiliser les colonnes originales
            csv_to_schema[csv_column_original] = schema_field
    
    # Utiliser le schéma depuis la config
    from src.common.pydantic_schemas import get_schema_class
    schema_class = get_schema_class(campaign_config['schema_class'])
    
    # Liste des participations à exclure (document_id ou participation_id)
    # Format: liste de strings comme "beko_part_22" ou "beko_part_22_numero_serie_0"
    excluded_participations = campaign_config.get('excluded_participations', [])
    excluded_document_ids = campaign_config.get('excluded_document_ids', [])
    
    for idx, row in df.iterrows():
        participation_id = f"{campaign_name}_part_{idx}"
        
        # Vérifier si cette participation doit être exclue
        if participation_id in excluded_participations:
            logger.debug(f"⏭️  Participation exclue: {participation_id}")
            continue
        
        # Log pour vérifier la ligne CSV (surtout pour numero_serie)
        # Utiliser la colonne normalisée ou originale selon use_normalized
        if use_normalized:
            numero_serie_col = normalize_column_name('Numero de série')
        else:
            numero_serie_col = 'Numero de série'
        if numero_serie_col in df.columns:
            numero_serie_value = row.get(numero_serie_col, 'N/A')
            logger.debug(f"📊 Ligne CSV {idx}: Numero de série (ground truth) = {numero_serie_value}")
        
        # Créer le ground truth complet pour cette participation
        ground_truth = {}
        
        # Initialiser tous les champs du schéma à None
        for field in schema_class.model_fields.keys():
            ground_truth[field] = None
        
        # Mapper les colonnes CSV vers les champs du schéma (utiliser les colonnes normalisées)
        for csv_column, schema_field in csv_to_schema.items():
            if csv_column in df.columns:
                value = row[csv_column]
                # Nettoyer la valeur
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
        
        # Traiter chaque colonne séparément
        for doc_column in document_columns:
            filenames = row.get(doc_column)
            
            if pd.isna(filenames) or str(filenames).strip() == '':
                continue
            
            # Gérer le cas où plusieurs fichiers sont séparés par virgule
            filename_list = str(filenames).split(',')
            
            # Déterminer le type de document basé sur le nom de la colonne
            if 'facture' in doc_column.lower() or 'ticket' in doc_column.lower():
                document_type = 'facture'
            elif 'serie' in doc_column.lower() or 'numéro' in doc_column.lower():
                document_type = 'numero_serie'
            elif 'carte' in doc_column.lower() and 'grise' in doc_column.lower():
                document_type = 'carte_grise'
            elif 'appareil' in doc_column.lower():
                document_type = 'photo_appareil'
            elif 'rib' in doc_column.lower() or 'bancaire' in doc_column.lower():
                document_type = 'rib'
            elif 'barres' in doc_column.lower() or 'code-barres' in doc_column.lower():
                document_type = 'code_barres'
            else:
                document_type = 'autre'
            
            # Créer un DocumentInfo pour chaque fichier de cette colonne
            for file_idx, filename in enumerate(filename_list):
                filename = filename.strip()
                if not filename:
                    continue
                
                file_path = uploads_dir / filename
                
                if not file_path.exists():
                    logger.warning(f"⚠️  Fichier introuvable: {file_path}")
                    continue
                
                # Déterminer le type de source
                source_type = 'Image'
                if file_path.suffix.lower() == '.pdf':
                    source_type = 'PDF'
                elif file_path.suffix.lower() in ['.jpg', '.jpeg', '.png', '.webp', '.tiff', '.bmp']:
                    source_type = 'Image'
                
                # Créer un document_id unique pour ce document
                document_id = f"{participation_id}_{document_type}_{file_idx}"
                
                # Vérifier si ce document_id doit être exclu
                if document_id in excluded_document_ids:
                    logger.debug(f"⏭️  Document exclu: {document_id}")
                    continue
                
                # Créer un ground truth partiel selon le type de document
                # Chaque type de document doit extraire seulement les champs qui lui sont attendus
                partial_ground_truth = create_partial_ground_truth(
                    ground_truth,
                    document_type,
                    doc_column,
                    campaign_name,
                    schema_class
                )
                
                # Stocker les valeurs brutes du CSV pour comparaison (surtout pour numero_serie)
                # Ces valeurs seront utilisées dans les logs pour comparer avec l'extraction
                # Utiliser les colonnes normalisées ou originales selon use_normalized
                if use_normalized:
                    numero_serie_col_ctx = normalize_column_name('Numero de série')
                    references_col_ctx = normalize_column_name('Références')
                    gencode_col_ctx = normalize_column_name('Gencode')
                else:
                    numero_serie_col_ctx = 'Numero de série'
                    references_col_ctx = 'Références'
                    gencode_col_ctx = 'Gencode'
                
                partial_ground_truth['_csv_raw'] = {
                    'numero_serie': row.get(numero_serie_col_ctx, None) if numero_serie_col_ctx in df.columns else None,
                    'references': row.get(references_col_ctx, None) if references_col_ctx in df.columns else None,
                    'gencode': row.get('gencode', None) if 'gencode' in df.columns else (row.get(gencode_col_ctx, None) if gencode_col_ctx in df.columns else None)
                }
                
                # Les logs de mapping sont désactivés - les logs d'extraction se trouvent dans base_extractor.py
                
                # Ajouter à eval_data (un document par entrée)
                eval_data.append({
                    'document_id': document_id,
                    'png_paths': [str(file_path)],  # Un seul fichier par document
                    'ground_truth': partial_ground_truth,  # Ground truth partiel selon le type de document
                    'source_type': source_type,
                    'document_type': document_type,
                    'document_column': doc_column,
                    'participation_id': participation_id,
                    'num_documents': 1,
                    'csv_row_index': idx  # Ajouter l'index de la ligne CSV pour traçabilité
                })
                
                logger.debug(f"✓ Document créé: {document_id} (colonne: {doc_column}, type: {document_type})")
    
    # Statistiques
    by_type = {}
    by_column = {}
    for item in eval_data:
        doc_type = item['document_type']
        doc_col = item['document_column']
        by_type[doc_type] = by_type.get(doc_type, 0) + 1
        by_column[doc_col] = by_column.get(doc_col, 0) + 1
    
    logger.info(f"✓ {len(eval_data)} documents chargés (séparés par colonne)")
    logger.info(f"   📊 Par type: {by_type}")
    logger.info(f"   📋 Par colonne: {by_column}")
    
    return eval_data

