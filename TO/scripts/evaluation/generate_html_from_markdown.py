#!/usr/bin/env python3
"""
Script pour générer un rapport HTML à partir d'un fichier markdown
avec images des documents originaux encodées en base64 pour illustrer chaque exemple d'erreur.
"""

import re
import base64
import json
from pathlib import Path
from datetime import datetime
from typing import Optional, List, Dict
import sys

try:
    import markdown
    MARKDOWN_AVAILABLE = True
except ImportError:
    MARKDOWN_AVAILABLE = False
    print("⚠️  Bibliothèque 'markdown' non disponible, utilisation de la conversion basique")

# Ajouter le répertoire racine au path
PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))


def load_image_paths_from_config(config_file: Path) -> Dict[str, Dict[str, str]]:
    """
    Charge les chemins d'images depuis le fichier de configuration EXEMPLES_RAPPORT_IMAGES.md.
    
    Returns:
        Dict {document_id: {'path': '/chemin/vers/dossier', 'note': 'note optionnelle'}}
    """
    image_paths = {}
    
    if not config_file.exists():
        return image_paths
    
    try:
        with open(config_file, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # Parser le fichier pour extraire les chemins
        # Format: Document ID suivi d'un chemin
        lines = content.split('\n')
        current_doc_id = None
        current_path = None
        current_note = None
        
        for i, line in enumerate(lines):
            line = line.strip()
            
            # Chercher les document IDs
            if '**Document ID:**' in line or 'Document ID:' in line:
                # Extraire le document_id
                match = re.search(r'`([^`]+)`', line)
                if match:
                    current_doc_id = match.group(1)
                    current_path = None
                    current_note = None
            
            # Chercher les chemins (lignes qui commencent par /)
            elif line.startswith('/') and current_doc_id:
                current_path = line
                # Vérifier s'il y a une note sur la ligne suivante
                if i + 1 < len(lines):
                    next_line = lines[i + 1].strip()
                    if '!!!important' in next_line.lower() or 'note' in next_line.lower():
                        current_note = next_line
                
                # Enregistrer le chemin
                if current_doc_id and current_path:
                    image_paths[current_doc_id] = {
                        'path': current_path,
                        'note': current_note or ''
                    }
                    current_doc_id = None
                    current_path = None
                    current_note = None
    
    except Exception as e:
        print(f"⚠️  Erreur lecture config images: {e}")
    
    return image_paths


def find_image_in_directory(doc_id: str, base_path: Path) -> Optional[Path]:
    """
    Trouve l'image correspondant à un document_id dans un répertoire.
    Cherche par nom de fichier ou par pattern.
    """
    if not base_path.exists():
        return None
    
    # Extraire le numéro de participation
    parts = doc_id.split('_')
    if len(parts) < 3 or parts[1] != 'part':
        return None
    
    part_num = parts[2]
    doc_type = '_'.join(parts[3:-1]) if len(parts) > 4 else parts[3] if len(parts) > 3 else ''
    
    # Chercher les fichiers image dans le répertoire
    image_extensions = ['.jpg', '.jpeg', '.png', '.pdf', '.webp', '.JPG', '.JPEG', '.PNG', '.PDF']
    
    # Chercher d'abord par pattern avec part_num et doc_type
    for ext in image_extensions:
        # Pattern: *part_{num}*{type}*
        if doc_type:
            for img_file in base_path.glob(f'*part_{part_num}*{doc_type}*{ext}'):
                if img_file.is_file():
                    return img_file
        # Pattern: *part_{num}*
        for img_file in base_path.glob(f'*part_{part_num}*{ext}'):
            if img_file.is_file():
                return img_file
        # Pattern: *{num}*
        for img_file in base_path.glob(f'*{part_num}*{ext}'):
            if img_file.is_file():
                return img_file
    
    # Si pas trouvé, chercher récursivement dans les sous-dossiers
    for ext in image_extensions:
        for img_file in base_path.rglob(f'*part_{part_num}*{ext}'):
            if img_file.is_file():
                return img_file
    
    # Si pas trouvé, chercher tous les fichiers image et prendre le premier
    # (pour les cas où il n'y a qu'une seule image dans le dossier)
    all_images = []
    for ext in image_extensions:
        all_images.extend(list(base_path.glob(f'*{ext}')))
        # Aussi chercher récursivement
        all_images.extend(list(base_path.rglob(f'*{ext}')))
    
    # Filtrer les doublons
    seen = set()
    unique_images = []
    for img in all_images:
        if img not in seen:
            seen.add(img)
            unique_images.append(img)
    
    if len(unique_images) == 1:
        return unique_images[0]
    
    return None


def find_validated_documents_dir(project_root: Path) -> Optional[Path]:
    """Trouve le répertoire des documents validés"""
    candidates = [
        project_root / 'new_process' / 'data' / 'documents',  # Chemin principal
        Path('/home/onyxia/work/takeoff/validated_documents'),  # Priorité pour Onyxia
        Path('/mnt/user-data/takeoff/validated_documents'),  # Ancien chemin Onyxia
        project_root / 'data' / 'validated_documents_for_upload',
        project_root / 'data' / 'validated_documents_for_upload_v1',
        project_root / 'validated_documents',
    ]
    for c in candidates:
        if c.exists():
            return c
    return project_root / 'new_process' / 'data' / 'documents'  # Retourner même si n'existe pas


def find_document_images_from_csv(document_id: str, campaign: str, validated_dir: Path, project_root: Path) -> List[Path]:
    """
    Trouve les images en utilisant la même logique que load_documents_by_column.
    Utilise le numéro de participation du document_id pour trouver la ligne dans le CSV.
    """
    import pandas as pd
    
    # Importer les fonctions nécessaires
    sys.path.insert(0, str(project_root / 'src'))
    from src.common.campaign_config import get_campaign_config
    
    # Chercher les CSV v3
    csv_dirs = [
        project_root / 'new_process' / 'data' / 'csv_filtres',
        project_root / 'csv',
        Path('/home/onyxia/work/takeoff/csv'),
    ]
    
    csv_file = None
    for csv_dir in csv_dirs:
        if not csv_dir.exists():
            continue
        potential_csv = csv_dir / f"df_{campaign}_evaluation_filtered_v3.csv"
        if potential_csv.exists():
            csv_file = potential_csv
            break
    
    if not csv_file:
        return []
    
    try:
        df = pd.read_csv(csv_file)
        
        # Supprimer la colonne "Unnamed: 0" si elle existe
        if 'Unnamed: 0' in df.columns:
            df = df.drop(columns=['Unnamed: 0'])
        
        # Charger la config de la campagne pour obtenir document_columns
        try:
            campaign_config = get_campaign_config(campaign)
            document_columns = campaign_config.get('document_columns', [])
            if not document_columns:
                document_columns = [campaign_config.get('image_column')] if campaign_config.get('image_column') else []
        except Exception as e:
            print(f"⚠️  Erreur chargement config pour {campaign}: {e}")
            document_columns = []
        
        # Extraire le numéro de participation depuis document_id
        # Format: {campaign}_part_{num}_{type}_{idx}
        parts = document_id.split('_')
        if len(parts) < 3 or parts[1] != 'part':
            return []
        part_num = int(parts[2])
        doc_type = '_'.join(parts[3:-1]) if len(parts) > 4 else parts[3] if len(parts) > 3 else ''
        file_idx = int(parts[-1]) if len(parts) > 4 and parts[-1].isdigit() else 0
        
        # Chercher la ligne correspondante (index 0-based, donc part_num - 1)
        row_idx = part_num - 1
        if row_idx >= len(df):
            return []
        
        row = df.iloc[row_idx]
        
        # Fonction de normalisation (identique à load_documents_by_column)
        def normalize_text(text):
            if pd.isna(text):
                return text
            text = str(text).lower()
            text = text.replace("'", "'").replace("'", "'").replace("'", "'")
            text = text.replace('"', '"').replace('"', '"')
            text = ' '.join(text.split())
            text = text.replace('-', ' ').replace('_', ' ')
            return text
        
        # Trouver la colonne correspondant au type de document
        target_column = None
        for doc_column in document_columns:
            # Déterminer le type de document basé sur le nom de la colonne (même logique que load_documents_by_column)
            if 'facture' in doc_column.lower() or 'ticket' in doc_column.lower():
                column_doc_type = 'facture'
            elif 'serie' in doc_column.lower() or 'numéro' in doc_column.lower():
                column_doc_type = 'numero_serie'
            elif 'carte' in doc_column.lower() and 'grise' in doc_column.lower():
                column_doc_type = 'carte_grise'
            elif 'appareil' in doc_column.lower():
                column_doc_type = 'photo_appareil'
            elif 'rib' in doc_column.lower() or 'bancaire' in doc_column.lower():
                column_doc_type = 'rib'
            elif 'barres' in doc_column.lower() or 'code-barres' in doc_column.lower():
                column_doc_type = 'code_barres'
            else:
                column_doc_type = 'autre'
            
            # Vérifier si cette colonne correspond au type de document recherché
            if column_doc_type == doc_type:
                # Vérifier si la colonne existe dans le CSV (avec correspondance flexible)
                if doc_column in df.columns:
                    target_column = doc_column
                    break
                else:
                    # Essayer correspondance flexible
                    doc_col_normalized = normalize_text(doc_column)
                    for csv_col in df.columns:
                        csv_col_normalized = normalize_text(csv_col)
                        if doc_col_normalized == csv_col_normalized:
                            target_column = csv_col
                            break
                    if target_column:
                        break
        
        if not target_column:
            # Si pas trouvé via config, chercher directement dans les colonnes
            for col in df.columns:
                col_lower = col.lower()
                if doc_type == 'code_barres' and ('barres' in col_lower or 'code-barres' in col_lower):
                    target_column = col
                    break
                elif doc_type == 'numero_serie' and ('serie' in col_lower or 'numéro' in col_lower):
                    target_column = col
                    break
                elif doc_type == 'facture' and 'facture' in col_lower:
                    target_column = col
                    break
        
        if not target_column:
            return []
        
        # Lire le nom de fichier depuis la colonne
        filenames = row.get(target_column)
        if pd.isna(filenames) or str(filenames).strip() == '':
            return []
        
        # Gérer le cas où plusieurs fichiers sont séparés par virgule (même logique que load_documents_by_column)
        filename_list = str(filenames).split(',')
        
        # Prendre le fichier à l'index file_idx
        if file_idx >= len(filename_list):
            return []
        
        filename = filename_list[file_idx].strip()
        if not filename:
            return []
        
        # Chercher le fichier dans validated_dir
        campaign_dirs = [
            validated_dir / campaign.lower(),
            validated_dir / campaign.upper(),
            validated_dir / campaign.capitalize(),
        ]
        
        for campaign_dir in campaign_dirs:
            if campaign_dir.exists():
                img_path = campaign_dir / filename
                if img_path.exists():
                    print(f"✅ Image trouvée pour {document_id}: {img_path.name} (colonne: {target_column}, file_idx: {file_idx})")
                    return [img_path]
        
        return []
    except Exception as e:
        print(f"⚠️  Erreur lecture CSV pour {document_id}: {e}")
        import traceback
        traceback.print_exc()
        return []
        
        # Si pas trouvé, chercher dans toutes les colonnes qui pourraient contenir des fichiers
        if not image_paths:
            for col in df.columns:
                col_lower = col.lower()
                # Vérifier si la colonne pourrait contenir un nom de fichier
                if any(keyword in col_lower for keyword in ['fichier', 'file', 'image', 'document', 'photo', 'scan']):
                    filename = row[col]
                    if pd.notna(filename) and str(filename).strip():
                        filename = str(filename).strip()
                        # Vérifier si c'est un nom de fichier (a une extension)
                        if '.' in filename and any(filename.lower().endswith(ext) for ext in ['.png', '.jpg', '.jpeg', '.pdf']):
                            campaign_dirs = [
                                validated_dir / campaign.lower(),
                                validated_dir / campaign.upper(),
                                validated_dir / campaign.capitalize(),
                            ]
                            for campaign_dir in campaign_dirs:
                                if campaign_dir.exists():
                                    img_path = campaign_dir / filename
                                    if img_path.exists() and img_path not in image_paths:
                                        image_paths.append(img_path)
                                        print(f"✅ Image trouvée pour {document_id}: {img_path.name} (colonne: {col})")
        
        return sorted(image_paths)
    except Exception as e:
        print(f"⚠️  Erreur lecture CSV pour {document_id}: {e}")
        return []


def find_document_images(document_id: str, campaign: str, validated_dir: Path, project_root: Path = None) -> List[Path]:
    """
    Trouve les images correspondant à un document ID.
    
    Format document_id: {campaign}_part_{num}_{type}_{idx}
    Exemple: nathan_part_1_code_barres_0
    """
    # D'abord essayer de trouver via CSV
    if project_root:
        csv_images = find_document_images_from_csv(document_id, campaign, validated_dir, project_root)
        if csv_images:
            return csv_images
    
    # Extraire le numéro de participation et le type de document
    parts = document_id.split('_')
    if len(parts) < 3 or parts[1] != 'part':
        return []
    
    part_num = parts[2]
    doc_type = '_'.join(parts[3:-1]) if len(parts) > 4 else parts[3] if len(parts) > 3 else ''
    idx = parts[-1] if len(parts) > 4 else ''
    
    # Chercher dans le dossier de la campagne
    campaign_dirs = [
        validated_dir / campaign.lower(),
        validated_dir / campaign.upper(),
        validated_dir / campaign.capitalize(),
        validated_dir / campaign,
    ]
    
    image_paths = []
    for campaign_dir in campaign_dirs:
        if not campaign_dir.exists():
            continue
        
        # Construire le nom de fichier exact
        # Format possible: {campaign}_part_{num}_{type}_{idx}.png
        exact_patterns = [
            f"{campaign}_part_{part_num}_{doc_type}_{idx}.png",
            f"{campaign}_part_{part_num}_{doc_type}_{idx}.jpg",
            f"{campaign}_part_{part_num}_{doc_type}_{idx}.jpeg",
        ]
        
        # Chercher d'abord avec le pattern exact
        for pattern in exact_patterns:
            for img_file in campaign_dir.glob(pattern):
                if img_file.is_file() and img_file not in image_paths:
                    image_paths.append(img_file)
        
        # Si pas trouvé, chercher avec des patterns plus génériques
        if not image_paths:
            # Pattern avec underscore et tiret pour doc_type
            doc_type_variants = [doc_type, doc_type.replace('_', '-'), doc_type.replace('-', '_')]
            for doc_type_var in doc_type_variants:
                patterns = [
                    f"{campaign}_part_{part_num}_{doc_type_var}_{idx}.*",
                    f"*part_{part_num}*{doc_type_var}*{idx}.*",
                    f"*part_{part_num}*{doc_type_var}.*",
                    f"*{campaign}*part_{part_num}*{doc_type_var}*",
                    f"*part_{part_num}*",
                ]
                for pattern in patterns:
                    for img_file in campaign_dir.glob(pattern):
                        if img_file.is_file() and img_file not in image_paths:
                            # Vérifier que le document_id correspond bien
                            stem = img_file.stem.lower().replace('_', '').replace('-', '')
                            doc_id_clean = document_id.lower().replace('_', '').replace('-', '')
                            # Vérifications plus souples
                            if (f"part{part_num}" in stem and 
                                (doc_id_clean in stem or doc_type_var.replace('_', '').replace('-', '') in stem or idx in stem)):
                                image_paths.append(img_file)
        
        if image_paths:
            break
    
    # Si toujours rien trouvé, essayer une recherche très large par part_num uniquement
    if not image_paths:
        for campaign_dir in campaign_dirs:
            if not campaign_dir.exists():
                continue
            for img_file in campaign_dir.glob(f"*part_{part_num}*"):
                if img_file.is_file() and img_file.suffix.lower() in ['.png', '.jpg', '.jpeg']:
                    image_paths.append(img_file)
                    break
            if image_paths:
                break
    
    return sorted(image_paths)


def encode_image_to_base64(image_path: Path) -> str:
    """
    Encode une image ou un PDF en base64 pour l'inclure directement dans le HTML.
    
    Args:
        image_path: Chemin vers l'image (PNG, JPG, SVG, etc.) ou PDF
    
    Returns:
        Chaîne base64 avec le préfixe data URI (ex: "data:image/png;base64,..." ou "data:application/pdf;base64,...")
    """
    if not image_path.exists():
        return ""
    
    try:
        # Déterminer le type MIME
        suffix = image_path.suffix.lower()
        mime_types = {
            '.png': 'image/png',
            '.jpg': 'image/jpeg',
            '.jpeg': 'image/jpeg',
            '.gif': 'image/gif',
            '.svg': 'image/svg+xml',
            '.webp': 'image/webp',
            '.pdf': 'application/pdf'
        }
        mime_type = mime_types.get(suffix, 'image/png')
        
        # Lire et encoder le fichier
        with open(image_path, 'rb') as f:
            file_data = f.read()
            base64_data = base64.b64encode(file_data).decode('utf-8')
            return f"data:{mime_type};base64,{base64_data}"
    except Exception as e:
        print(f"⚠️  Erreur lors de l'encodage de {image_path}: {e}")
        return ""


def extract_document_ids_from_markdown(markdown_content: str) -> Dict[str, str]:
    """
    Extrait tous les document IDs du markdown avec leur campagne associée.
    
    Returns:
        Dict {document_id: campaign}
    """
    document_ids = {}
    
    # Pattern pour trouver les document IDs
    # Format: **Document:** `{campaign}_part_{num}_{type}_{idx}`
    # Exemple: **Document:** `nathan_part_1_code_barres_0`
    pattern = r'\*\*Document:\*\*\s*`([a-z]+)_part_(\d+)_([a-z_]+)_(\d+)`'
    
    matches = re.finditer(pattern, markdown_content, re.IGNORECASE)
    for match in matches:
        campaign = match.group(1)
        part_num = match.group(2)
        doc_type = match.group(3)
        idx = match.group(4)
        doc_id = f"{campaign}_part_{part_num}_{doc_type}_{idx}"
        document_ids[doc_id] = campaign
    
    # Chercher aussi dans les tableaux
    # Format: | `nathan_part_1_code_barres_0` |
    table_pattern = r'\| `([a-z]+)_part_(\d+)_([a-z_]+)_(\d+)`'
    matches = re.finditer(table_pattern, markdown_content, re.IGNORECASE)
    for match in matches:
        campaign = match.group(1)
        part_num = match.group(2)
        doc_type = match.group(3)
        idx = match.group(4)
        doc_id = f"{campaign}_part_{part_num}_{doc_type}_{idx}"
        document_ids[doc_id] = campaign
    
    return document_ids


def find_evaluation_results(project_root: Path) -> List[Path]:
    """Trouve les fichiers detailed_results.jsonl dans les résultats d'évaluation"""
    results_dirs = [
        project_root / 'new_process' / 'results',
        project_root / 'results',
        project_root / 'results_onyxia',
    ]
    
    detailed_files = []
    for results_dir in results_dirs:
        if not results_dir.exists():
            continue
        # Chercher récursivement tous les detailed_results.jsonl
        for detailed_file in results_dir.rglob('detailed_results.jsonl'):
            detailed_files.append(detailed_file)
    
    return detailed_files


def load_model_predictions(document_ids: Dict[str, str], project_root: Path) -> Dict[str, Dict]:
    """
    Charge les prédictions du modèle pour chaque document ID depuis les résultats d'évaluation.
    
    Returns:
        Dict {document_id: {'extracted': {...}, 'expected': {...}, 'champs_evalues': {...}, 'image_paths': [...]}}
    """
    predictions = {}
    
    # Trouver tous les fichiers de résultats
    detailed_files = find_evaluation_results(project_root)
    
    print(f"📂 {len(detailed_files)} fichiers de résultats trouvés")
    
    for detailed_file in detailed_files:
        try:
            with open(detailed_file, 'r', encoding='utf-8') as f:
                for line in f:
                    if not line.strip():
                        continue
                    try:
                        doc_data = json.loads(line)
                        doc_id = doc_data.get('document_id', '')
                        
                        # Vérifier si ce document nous intéresse
                        if doc_id in document_ids:
                            # Extraire les données extraites et attendues
                            extracted = doc_data.get('donnees_extraites', {})
                            expected = doc_data.get('ground_truth', {})
                            champs_evalues = doc_data.get('champs_evalues', {})
                            
                            # Extraire les chemins d'images depuis document_info ou png_paths
                            image_paths = []
                            
                            # Chercher dans document_info
                            doc_info = doc_data.get('document_info', {})
                            if isinstance(doc_info, dict):
                                png_paths = doc_info.get('png_paths', [])
                                if png_paths:
                                    for p in png_paths:
                                        if p:
                                            img_path = Path(p)
                                            # Si chemin absolu, utiliser tel quel, sinon chercher dans validated_dir
                                            if img_path.is_absolute() and img_path.exists():
                                                image_paths.append(img_path)
                                            else:
                                                # Chercher dans le dossier de documents
                                                validated_dir = find_validated_documents_dir(project_root)
                                                if validated_dir:
                                                    # Extraire le nom de fichier
                                                    filename = img_path.name
                                                    campaign = document_ids.get(doc_id, '').lower()
                                                    potential_paths = [
                                                        validated_dir / campaign / filename,
                                                        validated_dir / campaign.upper() / filename,
                                                        validated_dir / campaign.capitalize() / filename,
                                                    ]
                                                    for pp in potential_paths:
                                                        if pp.exists():
                                                            image_paths.append(pp)
                                                            break
                            
                            # Si pas trouvé, chercher dans png_paths directement
                            if not image_paths:
                                png_paths = doc_data.get('png_paths', [])
                                if png_paths:
                                    for p in png_paths:
                                        if p:
                                            img_path = Path(p)
                                            if img_path.is_absolute() and img_path.exists():
                                                image_paths.append(img_path)
                                            else:
                                                # Chercher dans validated_dir
                                                validated_dir = find_validated_documents_dir(project_root)
                                                if validated_dir:
                                                    filename = img_path.name
                                                    campaign = document_ids.get(doc_id, '').lower()
                                                    potential_paths = [
                                                        validated_dir / campaign / filename,
                                                        validated_dir / campaign.upper() / filename,
                                                        validated_dir / campaign.capitalize() / filename,
                                                    ]
                                                    for pp in potential_paths:
                                                        if pp.exists():
                                                            image_paths.append(pp)
                                                            break
                            
                            predictions[doc_id] = {
                                'extracted': extracted,
                                'expected': expected,
                                'champs_evalues': champs_evalues,
                                'precision_document': doc_data.get('precision_document', 0),
                                'completion_document': doc_data.get('completion_document', 0),
                                'image_paths': image_paths,
                            }
                    except json.JSONDecodeError:
                        continue
        except Exception as e:
            print(f"⚠️  Erreur lecture {detailed_file}: {e}")
            continue
    
    print(f"✅ {len(predictions)} prédictions chargées")
    return predictions


def format_prediction_box(doc_id: str, predictions: Dict, campaign: str) -> str:
    """Formate une boîte avec les prédictions du modèle"""
    extracted = predictions.get('extracted', {})
    expected = predictions.get('expected', {})
    champs_evalues = predictions.get('champs_evalues', {})
    
    # Identifier le champ principal selon le type de document
    main_field = None
    if 'code_barres' in doc_id or 'code-barres' in doc_id:
        main_field = 'gencode'
    elif 'numero_serie' in doc_id:
        main_field = 'numero_serie'
    elif 'facture' in doc_id:
        main_field = 'numero_facture'
    
    # Construire le HTML de la prédiction
    html = '<div style="background-color: #f8f9fa; border: 2px solid #4dabf7; border-radius: 8px; padding: 15px; margin: 20px 0;">'
    html += f'<h4 style="margin-top: 0; color: #2c3e50;">🤖 Prédiction du modèle</h4>'
    
    # Afficher le champ principal si disponible
    if main_field and main_field in extracted:
        extracted_val = extracted[main_field]
        expected_val = expected.get(main_field, 'N/A')
        
        # Vérifier si c'est correct
        is_correct = False
        if main_field in champs_evalues:
            field_eval = champs_evalues[main_field]
            is_correct = field_eval.get('correct', False) if isinstance(field_eval, dict) else False
        
        status_color = '#28a745' if is_correct else '#dc3545'
        status_icon = '✅' if is_correct else '❌'
        
        html += f'<div style="margin-bottom: 10px;">'
        html += f'<strong style="color: #495057;">{main_field}:</strong><br>'
        html += f'<span style="color: {status_color}; font-weight: bold;">{status_icon} Extrait:</span> <code style="background-color: #e9ecef; padding: 2px 6px; border-radius: 3px;">{extracted_val}</code><br>'
        html += f'<span style="color: #6c757d;">Attendu:</span> <code style="background-color: #e9ecef; padding: 2px 6px; border-radius: 3px;">{expected_val}</code>'
        html += f'</div>'
    
    # Afficher les métriques
    precision = predictions.get('precision_document', 0)
    completion = predictions.get('completion_document', 0)
    
    html += f'<div style="margin-top: 10px; padding-top: 10px; border-top: 1px solid #dee2e6;">'
    html += f'<span style="color: #495057; font-size: 0.9em;">📊 Précision: <strong>{precision:.1f}%</strong> | Complétion: <strong>{completion:.1f}%</strong></span>'
    html += f'</div>'
    
    html += '</div>'
    
    return html


def load_csv_row_data(document_id: str, campaign: str, project_root: Path) -> Optional[Dict]:
    """
    Charge toutes les données de la ligne CSV correspondant à un document_id.
    
    Returns:
        Dict avec toutes les colonnes de la ligne CSV, ou None si non trouvé
    """
    import pandas as pd
    
    # Chercher les CSV v3
    csv_dirs = [
        project_root / 'new_process' / 'data' / 'csv_filtres',
        project_root / 'csv',
        Path('/home/onyxia/work/takeoff/csv'),
    ]
    
    csv_file = None
    for csv_dir in csv_dirs:
        if not csv_dir.exists():
            continue
        potential_csv = csv_dir / f"df_{campaign}_evaluation_filtered_v3.csv"
        if potential_csv.exists():
            csv_file = potential_csv
            break
    
    if not csv_file:
        return None
    
    try:
        df = pd.read_csv(csv_file)
        
        # Supprimer la colonne "Unnamed: 0" si elle existe
        if 'Unnamed: 0' in df.columns:
            df = df.drop(columns=['Unnamed: 0'])
        
        # Extraire le numéro de participation depuis document_id
        # Format: {campaign}_part_{num}_{type}_{idx}
        # IMPORTANT: Dans load_documents_by_column.py, participation_id = f"{campaign_name}_part_{idx}"
        # où idx est l'index du DataFrame (0-based). Donc nathan_part_1 = ligne 1 du CSV
        parts = document_id.split('_')
        if len(parts) < 3 or parts[1] != 'part':
            return None
        part_num = int(parts[2])
        
        # Le part_num dans le document_id correspond directement à l'index du DataFrame
        # car dans load_documents_by_column: participation_id = f"{campaign_name}_part_{idx}"
        row_idx = part_num
        if row_idx >= len(df):
            return None
        
        row = df.iloc[row_idx]
        
        # Convertir la ligne en dictionnaire
        row_data = {}
        for col in df.columns:
            value = row[col]
            # Convertir les valeurs NaN en None
            if pd.isna(value):
                row_data[col] = None
            else:
                row_data[col] = str(value).strip()
        
        return row_data
    
    except Exception as e:
        print(f"⚠️  Erreur lecture CSV pour {document_id}: {e}")
        return None


def find_image_from_csv_row(document_id: str, campaign: str, csv_row_data: Dict, validated_dir: Path, project_root: Path) -> List[Path]:
    """
    Trouve l'image en utilisant les données de la ligne CSV.
    Identifie la colonne d'image correspondant au type de document et extrait le nom de fichier.
    """
    import pandas as pd
    from src.common.campaign_config import get_campaign_config
    
    if not csv_row_data:
        return []
    
    try:
        # Charger la config de la campagne pour obtenir document_columns
        campaign_config = get_campaign_config(campaign)
        document_columns = campaign_config.get('document_columns', [])
        if not document_columns:
            document_columns = [campaign_config.get('image_column')] if campaign_config.get('image_column') else []
        
        # Extraire le type de document et l'index depuis document_id
        # IMPORTANT: Le part_num dans document_id correspond directement à l'index du DataFrame
        parts = document_id.split('_')
        if len(parts) < 3 or parts[1] != 'part':
            return []
        doc_type = '_'.join(parts[3:-1]) if len(parts) > 4 else parts[3] if len(parts) > 3 else ''
        file_idx = int(parts[-1]) if len(parts) > 4 and parts[-1].isdigit() else 0
        
        # Fonction de normalisation (identique à load_documents_by_column)
        def normalize_text(text):
            if pd.isna(text) or text is None:
                return ''
            text = str(text).lower()
            text = text.replace("'", "'").replace("'", "'").replace("'", "'")
            text = text.replace('"', '"').replace('"', '"')
            text = ' '.join(text.split())
            text = text.replace('-', ' ').replace('_', ' ')
            return text
        
        # Trouver la colonne correspondant au type de document
        target_column = None
        for doc_column in document_columns:
            # Déterminer le type de document basé sur le nom de la colonne
            if 'facture' in doc_column.lower() or 'ticket' in doc_column.lower():
                column_doc_type = 'facture'
            elif 'serie' in doc_column.lower() or 'numéro' in doc_column.lower():
                column_doc_type = 'numero_serie'
            elif 'carte' in doc_column.lower() and 'grise' in doc_column.lower():
                column_doc_type = 'carte_grise'
            elif 'appareil' in doc_column.lower():
                column_doc_type = 'photo_appareil'
            elif 'rib' in doc_column.lower() or 'bancaire' in doc_column.lower():
                column_doc_type = 'rib'
            elif 'barres' in doc_column.lower() or 'code-barres' in doc_column.lower():
                column_doc_type = 'code_barres'
            else:
                column_doc_type = 'autre'
            
            # Vérifier si cette colonne correspond au type de document recherché
            if column_doc_type == doc_type:
                # Vérifier si la colonne existe dans les données CSV
                if doc_column in csv_row_data:
                    target_column = doc_column
                    break
                else:
                    # Essayer correspondance flexible
                    doc_col_normalized = normalize_text(doc_column)
                    for csv_col in csv_row_data.keys():
                        csv_col_normalized = normalize_text(csv_col)
                        if doc_col_normalized == csv_col_normalized:
                            target_column = csv_col
                            break
                    if target_column:
                        break
        
        if not target_column:
            # Si pas trouvé via config, chercher directement dans les colonnes
            for col in csv_row_data.keys():
                col_lower = col.lower()
                if doc_type == 'code_barres' and ('barres' in col_lower or 'code-barres' in col_lower):
                    target_column = col
                    break
                elif doc_type == 'numero_serie' and ('serie' in col_lower or 'numéro' in col_lower):
                    target_column = col
                    break
                elif doc_type == 'facture' and 'facture' in col_lower:
                    target_column = col
                    break
        
        if not target_column:
            return []
        
        # Lire le nom de fichier depuis la colonne
        filenames = csv_row_data.get(target_column)
        if not filenames or str(filenames).strip() == '':
            return []
        
        # Gérer le cas où plusieurs fichiers sont séparés par virgule
        filename_list = [f.strip() for f in str(filenames).split(',') if f.strip()]
        
        # Prendre le fichier à l'index file_idx
        if file_idx >= len(filename_list):
            return []
        
        filename = filename_list[file_idx]
        if not filename:
            return []
        
        # Chercher le fichier dans validated_dir
        campaign_dirs = [
            validated_dir / campaign.lower(),
            validated_dir / campaign.upper(),
            validated_dir / campaign.capitalize(),
        ]
        
        # Aussi chercher dans les chemins de la config si disponibles
        image_paths = []
        for campaign_dir in campaign_dirs:
            if campaign_dir.exists():
                img_path = campaign_dir / filename
                if img_path.exists():
                    image_paths.append(img_path)
                    print(f"✅ Image trouvée pour {document_id} via CSV: {img_path.name} (colonne: {target_column}, file_idx: {file_idx})")
                    return image_paths
        
        # Si pas trouvé dans validated_dir, chercher récursivement
        for campaign_dir in campaign_dirs:
            if campaign_dir.exists():
                for img_file in campaign_dir.rglob(filename):
                    if img_file.is_file():
                        image_paths.append(img_file)
                        print(f"✅ Image trouvée pour {document_id} via CSV (récursif): {img_file.name}")
                        return image_paths
        
        return []
    
    except Exception as e:
        print(f"⚠️  Erreur recherche image depuis CSV pour {document_id}: {e}")
        import traceback
        traceback.print_exc()
        return []


def format_csv_row_data(csv_row_data: Dict, doc_id: str) -> str:
    """
    Formate toutes les données de la ligne CSV dans un tableau HTML lisible.
    """
    if not csv_row_data:
        return '<p style="color: #6c757d;">⚠️ Données CSV non disponibles</p>'
    
    html = '<div style="background: #ffffff; padding: 25px; border-radius: 12px; box-shadow: 0 4px 12px rgba(0,0,0,0.1); margin: 20px 0;">'
    html += f'<h4 style="margin-top: 0; color: #2c3e50; border-bottom: 2px solid #4dabf7; padding-bottom: 10px;">📊 Données CSV complètes - Ligne {doc_id}</h4>'
    html += '<table style="width: 100%; border-collapse: collapse; margin-top: 15px;">'
    html += '<thead><tr style="background: #4dabf7; color: white;"><th style="padding: 12px; text-align: left; width: 30%;">Colonne</th><th style="padding: 12px; text-align: left;">Valeur</th></tr></thead>'
    html += '<tbody>'
    
    # Trier les colonnes pour un affichage plus lisible
    sorted_cols = sorted(csv_row_data.keys())
    
    for i, col in enumerate(sorted_cols):
        value = csv_row_data[col]
        # Mettre en évidence les colonnes d'images
        is_image_col = any(keyword in col.lower() for keyword in ['image', 'fichier', 'file', 'photo', 'document', 'facture', 'ticket', 'serie', 'barres', 'code-barres', 'carte', 'grise'])
        row_style = 'background: #e7f3ff;' if is_image_col else ''
        if i % 2 == 0:
            row_style += 'background-color: #f8f9fa;' if not is_image_col else ''
        
        # Formater la valeur
        if value is None or value == '' or str(value).lower() == 'nan':
            display_value = '<em style="color: #6c757d;">(vide)</em>'
        else:
            display_value = str(value)
            # Limiter la longueur pour les valeurs très longues
            if len(display_value) > 200:
                display_value = display_value[:200] + '...'
        
        html += f'<tr style="{row_style}">'
        html += f'<td style="padding: 10px; border-bottom: 1px solid #dee2e6; font-weight: 600; color: #495057;">{col}</td>'
        html += f'<td style="padding: 10px; border-bottom: 1px solid #dee2e6; word-break: break-word;">{display_value}</td>'
        html += '</tr>'
    
    html += '</tbody></table>'
    html += '</div>'
    
    return html


def find_image_by_filename(filename: str, campaign: str, project_root: Path) -> Optional[Path]:
    """
    Trouve une image ou un PDF par son nom de fichier dans les répertoires de documents.
    Recherche aussi avec différentes casse et dans les sous-dossiers.
    """
    # Chercher dans plusieurs répertoires possibles
    search_dirs = [
        project_root / 'new_process' / 'data' / 'documents' / campaign.lower(),
        project_root / 'new_process' / 'data' / 'documents' / campaign.upper(),
        project_root / 'new_process' / 'data' / 'documents' / campaign.capitalize(),
        project_root / 'data' / 'validated_documents_for_upload' / campaign.lower(),
        project_root / 'data' / 'validated_documents_for_upload' / campaign.upper(),
        project_root / 'data' / 'validated_documents_for_upload' / campaign.capitalize(),
    ]
    
    # Essayer d'abord avec le nom exact
    for search_dir in search_dirs:
        if not search_dir.exists():
            continue
        img_path = search_dir / filename
        if img_path.exists():
            return img_path
    
    # Chercher récursivement avec le nom exact
    for search_dir in search_dirs:
        if not search_dir.exists():
            continue
        for img_file in search_dir.rglob(filename):
            if img_file.is_file():
                return img_file
    
    # Si pas trouvé, essayer avec différentes casse et extensions
    filename_lower = filename.lower()
    filename_upper = filename.upper()
    
    # Extraire le nom de base et l'extension
    filename_base = Path(filename).stem
    filename_ext = Path(filename).suffix.lower()
    
    # Extensions alternatives courantes
    alt_extensions = []
    if filename_ext in ['.jpg', '.jpeg']:
        alt_extensions = ['.jpg', '.jpeg']
    elif filename_ext == '.png':
        alt_extensions = ['.png']
    elif filename_ext == '.pdf':
        alt_extensions = ['.pdf']
    
    for search_dir in search_dirs:
        if not search_dir.exists():
            continue
        # Essayer avec minuscules
        img_path = search_dir / filename_lower
        if img_path.exists():
            return img_path
        # Essayer avec majuscules
        img_path = search_dir / filename_upper
        if img_path.exists():
            return img_path
        # Essayer avec différentes extensions
        for ext in alt_extensions:
            if ext != filename_ext:
                img_path = search_dir / f"{filename_base}{ext}"
                if img_path.exists():
                    return img_path
                img_path = search_dir / f"{filename_base.upper()}{ext}"
                if img_path.exists():
                    return img_path
                img_path = search_dir / f"{filename_base.lower()}{ext}"
                if img_path.exists():
                    return img_path
        # Chercher récursivement avec différentes casse
        for img_file in search_dir.rglob('*'):
            if img_file.is_file():
                img_name_lower = img_file.name.lower()
                filename_lower_full = filename_lower
                # Comparer sans tenir compte de l'extension exacte si c'est jpg/jpeg
                if (img_name_lower == filename_lower_full or 
                    img_name_lower == filename_upper.lower() or
                    (filename_base.lower() in img_name_lower and img_file.suffix.lower() in ['.jpg', '.jpeg', '.png', '.pdf'])):
                    # Vérifier que c'est bien le même fichier (même nom de base)
                    if Path(img_file.name).stem.lower() == filename_base.lower():
                        return img_file
    
    return None


def extract_image_filenames_from_markdown(markdown_content: str) -> Dict[str, List[str]]:
    """
    Extrait les noms de fichiers d'images mentionnés dans le markdown.
    Format: **Image:** `filename.jpg` ou **Images:** `file1.jpg` et `file2.jpg`
    
    Returns:
        Dict {document_id: [list of filenames]}
    """
    image_map = {}
    
    # Pattern pour trouver "**Image:** `filename.jpg`" ou "**Images:** `file1.jpg` et `file2.jpg`"
    # Chercher les sections avec document_id suivi d'une mention d'image
    lines = markdown_content.split('\n')
    current_doc_id = None
    
    for i, line in enumerate(lines):
        # Chercher les document IDs
        doc_id_pattern = r'`([a-z]+)_part_(\d+)_([a-z_]+)_(\d+)`'
        doc_match = re.search(doc_id_pattern, line, re.IGNORECASE)
        if doc_match:
            current_doc_id = doc_match.group(0).strip('`')
        
        # Chercher les mentions d'images
        if current_doc_id and ('**Image:**' in line or '**Images:**' in line):
            # Extraire les noms de fichiers
            # Format: **Image:** `filename.jpg`
            # Format: **Images:** `file1.jpg` et `file2.jpg`
            image_pattern = r'`([^`]+)`'
            filenames = re.findall(image_pattern, line)
            if filenames:
                image_map[current_doc_id] = filenames
    
    return image_map


def replace_code_blocks_with_images(html_content: str, document_ids: Dict[str, str], validated_dir: Path, project_root: Path, image_paths_config: Dict[str, Dict[str, str]] = None, markdown_content: str = None) -> str:
    """
    Remplace les mentions de documents par les données complètes de la ligne CSV et les prédictions du modèle.
    """
    # Charger les prédictions du modèle
    predictions = load_model_predictions(document_ids, project_root)
    
    # Extraire les noms d'images depuis le markdown si disponible
    image_filenames_map = {}
    if markdown_content:
        image_filenames_map = extract_image_filenames_from_markdown(markdown_content)
    
    # Pour chaque document ID, charger les données CSV et les afficher
    for doc_id, campaign in document_ids.items():
        # Charger toutes les données de la ligne CSV pour ce document
        csv_row_data = load_csv_row_data(doc_id, campaign, project_root)
        
        if csv_row_data:
            print(f"📊 Données CSV chargées pour {doc_id}: {len(csv_row_data)} colonnes")
        else:
            print(f"⚠️  Impossible de charger les données CSV pour {doc_id}")
        
        # Formater les données CSV
        csv_html = format_csv_row_data(csv_row_data, doc_id) if csv_row_data else '<p style="color: #dc3545;">⚠️ Données CSV non disponibles</p>'
        
        # Ajouter la prédiction du modèle si disponible
        prediction_html = ''
        if doc_id in predictions:
            prediction_html = format_prediction_box(doc_id, predictions[doc_id], campaign)
        
        # Chercher les images par nom de fichier si mentionnées dans le markdown
        images_html = ''
        if doc_id in image_filenames_map:
            image_filenames = image_filenames_map[doc_id]
            images_html = '<div style="display: flex; flex-wrap: wrap; gap: 15px;">'
            for filename in image_filenames:
                img_path = find_image_by_filename(filename, campaign, project_root)
                if img_path and img_path.exists():
                    base64_data = encode_image_to_base64(img_path)
                    if base64_data:
                        # Vérifier si c'est un PDF
                        if filename.lower().endswith('.pdf'):
                            # Pour les PDFs, utiliser un iframe ou un lien de téléchargement
                            images_html += f'<div style="flex: 1; min-width: 300px; max-width: 500px;"><iframe src="{base64_data}" style="width: 100%; height: 600px; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.1);" type="application/pdf"></iframe><p style="text-align: center; margin-top: 10px; color: #6c757d; font-size: 0.9em;">{filename}</p></div>'
                        else:
                            # Pour les images, utiliser une balise img
                            images_html += f'<div style="flex: 1; min-width: 300px; max-width: 500px;"><img src="{base64_data}" alt="{filename}" style="width: 100%; height: auto; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.1);" /><p style="text-align: center; margin-top: 10px; color: #6c757d; font-size: 0.9em;">{filename}</p></div>'
                        print(f"✅ Fichier trouvé et encodé: {filename} pour {doc_id}")
                    else:
                        images_html += f'<p style="color: #dc3545;">⚠️ Impossible d\'encoder le fichier: {filename}</p>'
                else:
                    images_html += f'<p style="color: #dc3545;">⚠️ Fichier non trouvé: {filename}</p>'
                    print(f"⚠️  Fichier non trouvé: {filename} pour {doc_id}")
            images_html += '</div>'
        
        # Créer le contenu à insérer avec la nouvelle structure :
        # 1. Rectangle CSV en haut
        # 2. Image(s) et prédiction côte à côte en dessous
        content_html = '<div class="document-container" style="margin: 20px 0;">'
        
        # 1. Rectangle CSV en haut
        content_html += '<div style="margin-bottom: 20px;">' + csv_html + '</div>'
        
        # 2. Image(s) et prédiction côte à côte en dessous
        content_html += '<div class="flex-container">'
        
        # Colonne gauche : Images
        if images_html:
            content_html += f'<div style="flex: 1; min-width: 300px;"><h4 style="margin-top: 0; color: #2c3e50; margin-bottom: 15px;">📷 Images du document</h4>{images_html}</div>'
        else:
            content_html += '<div style="flex: 1; min-width: 300px;"><div style="background: #f8f9fa; padding: 20px; border-radius: 12px; border: 2px dashed #dee2e6; text-align: center; color: #6c757d;"><p>⚠️ Aucune image disponible</p></div></div>'
        
        # Colonne droite : Prédiction
        if prediction_html:
            content_html += f'<div style="flex: 1; min-width: 300px;">{prediction_html}</div>'
        else:
            content_html += '<div style="flex: 1; min-width: 300px;"><div style="background: #f8f9fa; padding: 20px; border-radius: 12px; border: 2px dashed #dee2e6; text-align: center; color: #6c757d;"><p>⚠️ Prédiction non disponible</p></div></div>'
        
        content_html += '</div>'  # Fin du flex container
        content_html += '</div>'  # Fin du document-container
        
        # Remplacer la mention du document par les données CSV + prédiction
        # Utiliser un marqueur unique pour éviter les remplacements multiples
        marker = f"__DOCUMENT_REPLACED_{doc_id.replace('_', '')}__"
        
        # Vérifier si ce document a déjà été remplacé (chercher le marqueur ou le contenu HTML déjà inséré)
        if marker not in html_content and content_html not in html_content:
            patterns = [
                (rf'(<strong>Document:</strong>\s*<code>{re.escape(doc_id)}</code>)', r'\1\n' + marker + content_html),
                (rf'(\*\*Document:\*\*\s*`{re.escape(doc_id)}`)', r'\1\n' + marker + content_html),
                (rf'(Document:\s*`{re.escape(doc_id)}`)', r'\1\n' + marker + content_html),
                (rf'(<p><strong>Document:</strong>\s*<code>{re.escape(doc_id)}</code></p>)', r'\1\n' + marker + content_html),
            ]
            
            # Essayer chaque pattern mais ne remplacer qu'une seule fois
            replaced = False
            for pattern, replacement in patterns:
                if not replaced:
                    # Remplacer seulement la première occurrence
                    new_html, count = re.subn(pattern, replacement, html_content, count=1, flags=re.IGNORECASE)
                    if count > 0:
                        html_content = new_html
                        replaced = True
                        print(f"✅ Contenu ajouté pour {doc_id}")
            
            # Supprimer complètement les sections "Code de correction" (une seule fois par document)
            if replaced:
                # Supprimer les blocs de code Python
                html_content = re.sub(
                    r'<strong>Code de correction:</strong>.*?<pre><code[^>]*>.*?</code></pre>',
                    '',
                    html_content,
                    flags=re.DOTALL
                )
                # Supprimer aussi les mentions de "Code de correction" seules
                html_content = re.sub(
                    r'<p><strong>Code de correction:</strong></p>.*?<pre><code[^>]*>.*?</code></pre>',
                    '',
                    html_content,
                    flags=re.DOTALL
                )
                # Supprimer les sections avec "**Code de correction:**"
                html_content = re.sub(
                    r'\*\*Code de correction:\*\*.*?```.*?```',
                    '',
                    html_content,
                    flags=re.DOTALL
                )
    
    # Nettoyer les marqueurs à la fin
    html_content = re.sub(r'__DOCUMENT_REPLACED_[^_]+__', '', html_content)
    
    return html_content


def markdown_to_html(markdown_content: str) -> str:
    """
    Convertit le contenu markdown en HTML avec style moderne.
    """
    if MARKDOWN_AVAILABLE:
        # Utiliser la bibliothèque markdown pour une meilleure conversion
        md = markdown.Markdown(extensions=['tables', 'fenced_code', 'codehilite'])
        html = md.convert(markdown_content)
    else:
        # Conversion basique avec regex
        html = markdown_content
        
        # Convertir les titres
        html = re.sub(r'^# (.+)$', r'<h1>\1</h1>', html, flags=re.MULTILINE)
        html = re.sub(r'^## (.+)$', r'<h2>\1</h2>', html, flags=re.MULTILINE)
        html = re.sub(r'^### (.+)$', r'<h3>\1</h3>', html, flags=re.MULTILINE)
        html = re.sub(r'^#### (.+)$', r'<h4>\1</h4>', html, flags=re.MULTILINE)
        
        # Convertir le texte en gras
        html = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', html)
        
        # Convertir le texte en italique
        html = re.sub(r'\*(.+?)\*', r'<em>\1</em>', html)
        
        # Convertir les listes à puces
        html = re.sub(r'^- (.+)$', r'<li>\1</li>', html, flags=re.MULTILINE)
        html = re.sub(r'(<li>.*</li>)', r'<ul>\1</ul>', html, flags=re.DOTALL)
        
        # Convertir les listes numérotées
        html = re.sub(r'^\d+\. (.+)$', r'<li>\1</li>', html, flags=re.MULTILINE)
        
        # Convertir les blocs de code (mais on les supprimera après)
        html = re.sub(r'```python\n(.*?)```', r'<pre><code class="language-python">\1</code></pre>', html, flags=re.DOTALL)
        html = re.sub(r'```\n(.*?)```', r'<pre><code>\1</code></pre>', html, flags=re.DOTALL)
        html = re.sub(r'`(.+?)`', r'<code>\1</code>', html)
        
        # Convertir les séparateurs horizontaux
        html = re.sub(r'^---$', r'<hr>', html, flags=re.MULTILINE)
        
        # Convertir les tableaux
        lines = html.split('\n')
        in_table = False
        table_html = []
        for line in lines:
            if '|' in line:
                if not in_table:
                    in_table = True
                    table_html.append('<table class="table">')
                cells = [cell.strip() for cell in line.split('|')[1:-1]]
                if all(cell.startswith('-') or not cell for cell in cells):
                    table_html.append('<thead><tr>')
                    for cell in cells:
                        table_html.append(f'<th>{cell.replace("-", "").strip()}</th>')
                    table_html.append('</tr></thead><tbody>')
                else:
                    table_html.append('<tr>')
                    for cell in cells:
                        table_html.append(f'<td>{cell}</td>')
                    table_html.append('</tr>')
            else:
                if in_table:
                    table_html.append('</tbody></table>')
                    in_table = False
                table_html.append(line)
        
        if in_table:
            table_html.append('</tbody></table>')
        
        html = '\n'.join(table_html)
        
        # Convertir les paragraphes
        paragraphs = html.split('\n\n')
        html_paragraphs = []
        for para in paragraphs:
            para = para.strip()
            if para and not para.startswith('<') and not para.startswith('#'):
                html_paragraphs.append(f'<p>{para}</p>')
            else:
                html_paragraphs.append(para)
        html = '\n'.join(html_paragraphs)
    
    return html


def remove_duplicate_sections(html_content: str) -> str:
    """
    Supprime les sections HTML dupliquées en détectant les blocs identiques (H2, H3, H4).
    Parse le HTML de manière hiérarchique pour détecter les sections complètes.
    """
    import re
    
    # Séparer le header et le footer
    header_match = re.match(r'(.*?<main>)', html_content, re.DOTALL)
    header = header_match.group(1) if header_match else ""
    
    footer_match = re.search(r'(</main>.*?</html>)', html_content, re.DOTALL)
    footer = footer_match.group(1) if footer_match else ""
    
    # Extraire le contenu du main
    main_match = re.search(r'<main>(.*?)</main>', html_content, re.DOTALL)
    if not main_match:
        return html_content
    
    main_content = main_match.group(1)
    
    # Parser ligne par ligne pour construire les sections hiérarchiques
    lines = main_content.split('\n')
    seen_signatures = {}
    cleaned_lines = []
    current_section = []
    current_level = None
    current_title = None
    
    i = 0
    while i < len(lines):
        line = lines[i]
        
        # Détecter un titre H2, H3 ou H4
        title_match = re.search(r'<h([234])>(.*?)</h\1>', line)
        if title_match:
            level = int(title_match.group(1))
            title_text = re.sub(r'<[^>]+>', '', title_match.group(2)).strip()
            
            # Si on avait une section précédente, la traiter
            if current_section:
                section_content = '\n'.join(current_section)
                # Normaliser pour la comparaison
                normalized = re.sub(r'\s+', ' ', section_content).strip()
                # Créer une signature basée sur le niveau, titre et contenu
                content_preview = normalized[:1500]  # 1500 caractères pour être plus précis
                signature = f"h{current_level}:{current_title}:{content_preview}"
                
                if signature not in seen_signatures:
                    seen_signatures[signature] = True
                    cleaned_lines.extend(current_section)
                else:
                    print(f"⚠️  Section dupliquée supprimée: H{current_level} - {current_title[:50]}...")
            
            # Commencer une nouvelle section
            current_level = level
            current_title = title_text
            current_section = [line]
        else:
            # Ajouter la ligne à la section courante
            if current_section is not None:
                current_section.append(line)
            else:
                cleaned_lines.append(line)
        
        i += 1
    
    # Traiter la dernière section
    if current_section:
        section_content = '\n'.join(current_section)
        normalized = re.sub(r'\s+', ' ', section_content).strip()
        content_preview = normalized[:1500]
        signature = f"h{current_level}:{current_title}:{content_preview}"
        
        if signature not in seen_signatures:
            cleaned_lines.extend(current_section)
        else:
            print(f"⚠️  Section dupliquée supprimée: H{current_level} - {current_title[:50]}...")
    
    # Reconstruire le HTML
    cleaned_main = '\n'.join(cleaned_lines)
    return header + cleaned_main + footer


def generate_html_report(markdown_file: Path, output_file: Path):
    """
    Génère un rapport HTML à partir d'un fichier markdown avec images des documents.
    """
    # Lire le markdown
    with open(markdown_file, 'r', encoding='utf-8') as f:
        markdown_content = f.read()
    
    # Extraire les document IDs
    document_ids = extract_document_ids_from_markdown(markdown_content)
    print(f"📋 {len(document_ids)} documents identifiés dans le markdown")
    
    # Trouver le répertoire des documents validés
    validated_dir = find_validated_documents_dir(PROJECT_ROOT)
    if not validated_dir:
        print("⚠️  Répertoire des documents validés introuvable")
        validated_dir = PROJECT_ROOT / 'data' / 'validated_documents_for_upload'
    
    print(f"📁 Répertoire des documents validés: {validated_dir}")
    
    # Convertir en HTML
    html_body = markdown_to_html(markdown_content)
    
    # Charger les chemins d'images depuis le fichier de configuration
    config_file = PROJECT_ROOT / 'docs' / 'EXEMPLES_RAPPORT_IMAGES.md'
    image_paths_config = load_image_paths_from_config(config_file)
    print(f"📋 {len(image_paths_config)} chemins d'images chargés depuis la config")
    
    # Remplacer les blocs de code par les images des documents avec prédictions
    html_body = replace_code_blocks_with_images(html_body, document_ids, validated_dir, PROJECT_ROOT, image_paths_config, markdown_content)
    
    # Supprimer les sections dupliquées
    print("🔍 Recherche et suppression des sections dupliquées...")
    html_body = remove_duplicate_sections(html_body)
    
    # Supprimer toutes les sections "Code de correction" restantes (plus agressif)
    # Supprimer les blocs de code complets
    html_body = re.sub(
        r'<strong>Code de correction:</strong>.*?</pre>',
        '',
        html_body,
        flags=re.DOTALL | re.IGNORECASE
    )
    html_body = re.sub(
        r'<p><strong>Code de correction:</strong></p>.*?</pre>',
        '',
        html_body,
        flags=re.DOTALL | re.IGNORECASE
    )
    html_body = re.sub(
        r'<h[34]>.*?Code de correction.*?</h[34]>.*?</pre>',
        '',
        html_body,
        flags=re.DOTALL | re.IGNORECASE
    )
    # Supprimer les mentions seules de "Code de correction"
    html_body = re.sub(
        r'<p><strong>Code de correction:</strong></p>',
        '',
        html_body,
        flags=re.IGNORECASE
    )
    html_body = re.sub(
        r'<strong>Code de correction:</strong>',
        '',
        html_body,
        flags=re.IGNORECASE
    )
    
    # Créer le HTML complet avec style
    html_template = f'''<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Erreurs de Données CSV - Exemples et Corrections</title>
    <style>
        * {{
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }}
        
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
            line-height: 1.7;
            color: #212529;
            background: linear-gradient(to bottom, #f8f9fa 0%, #ffffff 100px);
            padding: 40px 20px;
            max-width: 1400px;
            margin: 0 auto;
        }}
        
        @media (max-width: 768px) {{
            body {{
                padding: 20px 10px;
            }}
        }}
        
        h1 {{
            color: #1a1a1a;
            border-bottom: 3px solid #4dabf7;
            padding-bottom: 10px;
            margin-bottom: 30px;
            font-size: 2.5em;
        }}
        
        h2 {{
            color: #2c3e50;
            margin-top: 40px;
            margin-bottom: 20px;
            padding-left: 10px;
            border-left: 4px solid #4dabf7;
            font-size: 2em;
        }}
        
        h3 {{
            color: #34495e;
            margin-top: 35px;
            margin-bottom: 20px;
            font-size: 1.6em;
            padding: 15px;
            background: linear-gradient(to right, #e7f3ff 0%, transparent 100%);
            border-left: 5px solid #4dabf7;
            border-radius: 6px;
        }}
        
        h4 {{
            color: #495057;
            margin-top: 30px;
            margin-bottom: 15px;
            font-size: 1.3em;
            font-weight: 600;
            padding: 10px 15px;
            background: #f8f9fa;
            border-left: 4px solid #6c757d;
            border-radius: 4px;
        }}
        
        h4:first-of-type {{
            margin-top: 0;
        }}
        
        p {{
            margin-bottom: 15px;
            text-align: justify;
        }}
        
        ul, ol {{
            margin-left: 30px;
            margin-bottom: 20px;
        }}
        
        li {{
            margin-bottom: 8px;
        }}
        
        code {{
            background-color: #f1f3f5;
            padding: 2px 6px;
            border-radius: 3px;
            font-family: 'Courier New', monospace;
            font-size: 0.9em;
            color: #e83e8c;
        }}
        
        pre {{
            background-color: #282c34;
            color: #abb2bf;
            padding: 20px;
            border-radius: 8px;
            overflow-x: auto;
            margin: 20px 0;
            border-left: 4px solid #4dabf7;
        }}
        
        pre code {{
            background-color: transparent;
            color: inherit;
            padding: 0;
        }}
        
        table {{
            width: 100%;
            border-collapse: collapse;
            margin: 20px 0;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }}
        
        table thead {{
            background-color: #4dabf7;
            color: white;
        }}
        
        table th {{
            padding: 12px;
            text-align: left;
            font-weight: bold;
        }}
        
        table td {{
            padding: 10px;
            border-bottom: 1px solid #dee2e6;
        }}
        
        table tbody tr:hover {{
            background-color: #f8f9fa;
        }}
        
        table tbody tr:nth-child(even) {{
            background-color: #f8f9fa;
        }}
        
        hr {{
            border: none;
            border-top: 2px solid #dee2e6;
            margin: 30px 0;
        }}
        
        strong {{
            color: #2c3e50;
            font-weight: 600;
        }}
        
        .highlight {{
            background-color: #fff3cd;
            padding: 2px 4px;
            border-radius: 3px;
        }}
        
        .success {{
            color: #28a745;
            font-weight: bold;
        }}
        
        .warning {{
            color: #ffc107;
            font-weight: bold;
        }}
        
        .error {{
            color: #dc3545;
            font-weight: bold;
        }}
        
        .info-box {{
            background-color: #e7f3ff;
            border-left: 4px solid #4dabf7;
            padding: 15px;
            margin: 20px 0;
            border-radius: 4px;
        }}
        
        .success-box {{
            background-color: #d4edda;
            border-left: 4px solid #28a745;
            padding: 15px;
            margin: 20px 0;
            border-radius: 4px;
        }}
        
        .warning-box {{
            background-color: #fff3cd;
            border-left: 4px solid #ffc107;
            padding: 15px;
            margin: 20px 0;
            border-radius: 4px;
        }}
        
        img {{
            max-width: 100%;
            height: auto;
            border-radius: 8px;
            box-shadow: 0 4px 6px rgba(0,0,0,0.1);
            margin: 20px 0;
        }}
        
        .document-container {{
            background: #ffffff;
            border: 1px solid #dee2e6;
            border-radius: 12px;
            padding: 25px;
            margin: 30px 0;
            box-shadow: 0 2px 8px rgba(0,0,0,0.08);
        }}
        
        .document-container > div:first-child {{
            margin-bottom: 25px;
        }}
        
        .document-container .flex-container {{
            display: flex;
            gap: 25px;
            align-items: flex-start;
            flex-wrap: wrap;
        }}
        
        @media (max-width: 768px) {{
            .document-container .flex-container {{
                flex-direction: column;
            }}
        }}
        
        .image-container {{
            background: #ffffff;
            padding: 25px;
            border-radius: 12px;
            box-shadow: 0 4px 12px rgba(0,0,0,0.1);
            transition: transform 0.2s, box-shadow 0.2s;
        }}
        
        .image-container:hover {{
            transform: translateY(-2px);
            box-shadow: 0 6px 16px rgba(0,0,0,0.15);
        }}
        
        .prediction-container {{
            background: #ffffff;
            padding: 25px;
            border-radius: 12px;
            box-shadow: 0 4px 12px rgba(0,0,0,0.1);
        }}
        
        .csv-data-container {{
            background: #ffffff;
            padding: 25px;
            border-radius: 12px;
            box-shadow: 0 4px 12px rgba(0,0,0,0.1);
            overflow-x: auto;
        }}
        
        .csv-data-container table {{
            font-size: 0.9em;
        }}
        
        .csv-data-container th {{
            position: sticky;
            top: 0;
            z-index: 10;
        }}
        
        @media print {{
            body {{
                padding: 0;
                background: white;
            }}
            h1, h2, h3 {{
                page-break-after: avoid;
            }}
            .document-container {{
                page-break-inside: avoid;
            }}
        }}
    </style>
</head>
<body>
    <header style="margin-bottom: 50px; padding: 30px; background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); border-radius: 12px; box-shadow: 0 4px 12px rgba(0,0,0,0.15);">
        <h1 style="color: white; border: none; margin-bottom: 15px;">📋 Erreurs de Données CSV - Exemples et Corrections Appliquées</h1>
        <div style="color: rgba(255,255,255,0.95); font-size: 0.95em; margin-top: 15px; display: flex; flex-wrap: wrap; gap: 20px;">
            <span><strong>📅 Date:</strong> {datetime.now().strftime("%d %B %Y")}</span>
            <span><strong>📊 Total d'erreurs:</strong> 146 cas</span>
            <span><strong>✅ Corrections appliquées:</strong> 146 cas (100%)</span>
        </div>
    </header>
    
    <main>
        {html_body}
    </main>
    
    <footer style="margin-top: 60px; padding-top: 20px; border-top: 2px solid #dee2e6; text-align: center; color: #6c757d; font-size: 0.9em;">
        <p>Rapport généré le {datetime.now().strftime("%d %B %Y à %H:%M")}</p>
        <p>Document source: {markdown_file.name}</p>
    </footer>
</body>
</html>'''
    
    # Sauvegarder le HTML
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write(html_template)
    
    print(f"✅ Rapport HTML généré: {output_file}")


def main():
    """Point d'entrée principal"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Générer un rapport HTML depuis un markdown avec images des documents')
    parser.add_argument('--input', type=str, default='docs/ERREURS_DONNEES_CSV_AVEC_CORRECTIONS.md',
                       help='Fichier markdown d\'entrée')
    parser.add_argument('--output', type=str, default=None,
                       help='Fichier HTML de sortie (par défaut: input avec extension .html)')
    
    args = parser.parse_args()
    
    input_file = PROJECT_ROOT / args.input
    if not input_file.exists():
        print(f"❌ Fichier introuvable: {input_file}")
        sys.exit(1)
    
    if args.output:
        output_file = PROJECT_ROOT / args.output
    else:
        output_file = input_file.with_suffix('.html')
    
    generate_html_report(input_file, output_file)
    print(f"📄 Rapport disponible: {output_file}")


if __name__ == '__main__':
    main()
