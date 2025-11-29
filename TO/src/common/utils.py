"""
Fonctions utilitaires pour le projet Takeoff
"""

import base64
import json
import yaml
import os
from pathlib import Path
from typing import List, Dict, Any, Optional, TYPE_CHECKING
import logging
from datetime import datetime

if TYPE_CHECKING:
    from PIL import Image

logger = logging.getLogger(__name__)


def detect_and_correct_orientation(img: 'Image.Image') -> 'Image.Image':
    """
    Détecte et corrige l'orientation d'une image de document.
    Utilise une combinaison de méthodes pour détecter si le document est à l'envers.
    
    Args:
        img: Image PIL
        
    Returns:
        Image PIL corrigée
    """
    try:
        import numpy as np
        from PIL import ImageFilter
        
        # Convertir en array numpy pour analyse
        img_array = np.array(img.convert('RGB'))
        height, width = img_array.shape[:2]
        
        # Méthode 1 : Analyser la distribution des pixels clairs/sombres
        # Les documents ont généralement plus de blanc en haut (en-tête) qu'en bas
        
        # Diviser l'image en 4 quadrants
        top_half = img_array[:height//2, :]
        bottom_half = img_array[height//2:, :]
        left_half = img_array[:, :width//2]
        right_half = img_array[:, width//2:]
        
        # Calculer la luminosité moyenne par quadrant
        def avg_brightness(region):
            if len(region.shape) == 3:
                return np.mean(region)
            return np.mean(region)
        
        top_brightness = avg_brightness(top_half)
        bottom_brightness = avg_brightness(bottom_half)
        left_brightness = avg_brightness(left_half)
        right_brightness = avg_brightness(right_half)
        
        # Méthode 2 : Analyser les gradients verticaux (textes horizontaux)
        # Convertir en niveaux de gris pour analyse
        gray = img.convert('L')
        gray_array = np.array(gray)
        
        # Calculer les gradients verticaux (détection de lignes horizontales de texte)
        # Plus de gradients verticaux = plus de lignes de texte horizontales
        vertical_gradients = np.abs(np.diff(gray_array, axis=0))
        horizontal_gradients = np.abs(np.diff(gray_array, axis=1))
        
        # Compter les gradients significatifs
        vertical_strength = np.sum(vertical_gradients > 30)
        horizontal_strength = np.sum(horizontal_gradients > 30)
        
        # Décision de rotation
        rotation_needed = 0
        
        # Si plus de blanc en bas qu'en haut, probablement à l'envers (180°)
        if bottom_brightness > top_brightness + 10:  # Seuil ajustable
            # Vérifier avec les gradients pour confirmer
            # Si les gradients verticaux sont forts, c'est bien du texte horizontal
            if vertical_strength > horizontal_strength * 1.2:
                rotation_needed = 180
                logger.debug(f"Rotation 180° détectée (blanc bas={bottom_brightness:.1f} > haut={top_brightness:.1f})")
        
        # Si plus de blanc à droite qu'à gauche, probablement tourné à 90° (portrait)
        elif right_brightness > left_brightness + 10 and width < height:
            # Vérifier si les gradients horizontaux dominent (texte vertical)
            if horizontal_strength > vertical_strength * 1.2:
                rotation_needed = 90
                logger.debug(f"Rotation 90° détectée (blanc droite={right_brightness:.1f} > gauche={left_brightness:.1f})")
        
        # Si plus de blanc à gauche qu'à droite, probablement tourné à -90° (270°)
        elif left_brightness > right_brightness + 10 and width < height:
            if horizontal_strength > vertical_strength * 1.2:
                rotation_needed = 270
                logger.debug(f"Rotation 270° détectée (blanc gauche={left_brightness:.1f} > droite={right_brightness:.1f})")
        
        # Appliquer la rotation si nécessaire
        if rotation_needed > 0:
            img = img.rotate(-rotation_needed, expand=True)
            logger.info(f"🔄 Document corrigé : rotation de {rotation_needed}° appliquée")
        
        return img
        
    except Exception as e:
        logger.warning(f"Erreur détection orientation: {e}, image non modifiée")
        return img


def setup_logging(log_file: str, level=logging.INFO):
    """Configure le système de logging"""
    logging.basicConfig(
        level=level,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(log_file),
            logging.StreamHandler()
        ]
    )
    return logging.getLogger(__name__)


def load_yaml_config(config_path: str) -> Dict:
    """Charge un fichier de configuration YAML"""
    with open(config_path, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


def load_json(file_path: str) -> Dict:
    """Charge un fichier JSON"""
    with open(file_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def save_json(data: Any, file_path: str, indent=2):
    """Sauvegarde des données en JSON"""
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    with open(file_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=indent, ensure_ascii=False, default=str)


def save_jsonl(data: List[Dict], file_path: str):
    """Sauvegarde des données en format JSONL (1 JSON par ligne)"""
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    with open(file_path, 'w', encoding='utf-8') as f:
        for item in data:
            json.dump(item, f, ensure_ascii=False, default=str)
            f.write('\n')


def load_jsonl(file_path: str) -> List[Dict]:
    """Charge un fichier JSONL"""
    data = []
    with open(file_path, 'r', encoding='utf-8') as f:
        for line in f:
            if line.strip():
                data.append(json.loads(line))
    return data


def encode_image_to_base64(image_path: str) -> str:
    """Encode une image en base64"""
    with open(image_path, 'rb') as image_file:
        return base64.b64encode(image_file.read()).decode('utf-8')


def encode_file_to_base64(file_path: str, is_pdf: bool = False, dpi: int = 300, max_dimension: int = 4096) -> List[str]:
    """
    Encode un fichier (PDF ou image) en base64.
    Pour les PDFs, convertit en PNG en mémoire.
    Pour les images, encode directement.
    
    Args:
        file_path: Chemin vers le fichier
        is_pdf: Si True, c'est un PDF à convertir
        dpi: DPI pour conversion PDF
        max_dimension: Dimension maximale pour redimensionnement
    
    Returns:
        Liste de strings base64 (une par page pour PDF, une seule pour image)
    """
    if is_pdf:
        # Convertir PDF en PNG en mémoire
        import fitz  # PyMuPDF
        import io
        from PIL import Image, ImageOps
        
        png_images_b64 = []
        pdf_document = fitz.open(file_path)
        num_pages = len(pdf_document)
        
        for page_num in range(num_pages):
            page = pdf_document[page_num]
            
            # Calculer le facteur de zoom
            zoom = dpi / 72
            mat = fitz.Matrix(zoom, zoom)
            
            # Rendre la page en image
            pix = page.get_pixmap(matrix=mat, alpha=False)
            
            # Convertir pixmap en PIL Image
            img_data = pix.tobytes("png")
            img = Image.open(io.BytesIO(img_data))
            
            # Appliquer rotation EXIF si nécessaire
            try:
                img = ImageOps.exif_transpose(img)
            except Exception:
                pass
            
            # Détection et correction de l'orientation (pour documents à l'envers)
            img = detect_and_correct_orientation(img)
            
            # Normaliser le mode de couleur
            if img.mode not in ('RGB', 'L'):
                if img.mode == 'RGBA':
                    background = Image.new('RGB', img.size, (255, 255, 255))
                    background.paste(img, mask=img.split()[3] if img.mode == 'RGBA' else None)
                    img = background
                else:
                    img = img.convert('RGB')
            
            # Redimensionner si trop grande (préserver le ratio)
            original_size = img.size
            if max(img.size) > max_dimension:
                ratio = max_dimension / max(img.size)
                new_size = tuple(int(dim * ratio) for dim in img.size)
                img = img.resize(new_size, Image.Resampling.LANCZOS)
                logger.debug(f"PDF page {page_num+1} redimensionnée {original_size} -> {img.size}")
            
            # Amélioration adaptative de la qualité pour documents PDF
            from PIL import ImageEnhance, ImageFilter
            import numpy as np
            try:
                import cv2
            except ImportError:
                cv2 = None
            
            # Convertir en array pour analyse
            img_array = np.array(img.convert('RGB'))
            gray_array = np.array(img.convert('L'))
            
            # Analyser la luminosité moyenne
            brightness = np.mean(img_array)
            
            # Correction adaptative de la luminosité si trop sombre
            if brightness < 120:
                enhancer = ImageEnhance.Brightness(img)
                brightness_factor = min(180 / brightness if brightness > 0 else 1.2, 1.5)
                img = enhancer.enhance(brightness_factor)
                logger.debug(f"PDF page {page_num+1}: correction luminosité (facteur {brightness_factor:.2f})")
                # Recalculer les arrays après correction
                img_array = np.array(img.convert('RGB'))
                gray_array = np.array(img.convert('L'))
            
            # Analyser le contraste
            contrast = np.std(gray_array)
            
            # Correction adaptative du contraste
            if contrast < 30:  # Contraste très faible (< seuil QC)
                enhancer = ImageEnhance.Contrast(img)
                target_contrast = 35  # Légèrement au-dessus du seuil pour marge de sécurité
                contrast_factor = min(target_contrast / contrast if contrast > 0 else 1.4, 1.6)
                img = enhancer.enhance(contrast_factor)
                logger.debug(f"PDF page {page_num+1}: correction contraste agressive (facteur {contrast_factor:.2f}, {contrast:.1f} → ~{target_contrast})")
                gray_array = np.array(img.convert('L'))
            elif contrast < 50:
                enhancer = ImageEnhance.Contrast(img)
                contrast_factor = min(50 / contrast if contrast > 0 else 1.3, 1.5)
                img = enhancer.enhance(contrast_factor)
                logger.debug(f"PDF page {page_num+1}: correction contraste (facteur {contrast_factor:.2f})")
                gray_array = np.array(img.convert('L'))
            else:
                # Amélioration légère du contraste
                enhancer = ImageEnhance.Contrast(img)
                img = enhancer.enhance(1.1)
            
            # Analyser la netteté
            is_blurry = False
            if cv2 is not None:
                try:
                    laplacian_var = cv2.Laplacian(gray_array, cv2.CV_64F).var()
                    is_blurry = laplacian_var < 100
                except Exception:
                    gradients = np.abs(np.diff(gray_array, axis=0))
                    sharpness = np.mean(gradients)
                    is_blurry = sharpness < 5.0
            else:
                gradients = np.abs(np.diff(gray_array, axis=0))
                sharpness = np.mean(gradients)
                is_blurry = sharpness < 5.0
            
            # Amélioration adaptative de la netteté
            if is_blurry:
                img = img.filter(ImageFilter.UnsharpMask(radius=2, percent=200, threshold=3))
                logger.debug(f"PDF page {page_num+1}: amélioration netteté agressive")
            else:
                img = img.filter(ImageFilter.UnsharpMask(radius=1, percent=150, threshold=3))
            
            # Normaliser la résolution minimale (augmentée pour meilleure qualité)
            min_dimension = 1200  # Augmenté de 800 à 1200
            if min(img.size) < min_dimension:
                scale_factor = min_dimension / min(img.size)
                new_size = tuple(int(dim * scale_factor) for dim in img.size)
                img = img.resize(new_size, Image.Resampling.LANCZOS)
                logger.debug(f"PDF page {page_num+1} agrandie pour résolution minimale: {img.size}")
            
            # Convertir en RGB si nécessaire (final check)
            if img.mode != 'RGB':
                img = img.convert('RGB')
            
            # Convertir en bytes PNG puis base64
            png_bytes = io.BytesIO()
            img.save(png_bytes, format='PNG')
            png_images_b64.append(base64.b64encode(png_bytes.getvalue()).decode('utf-8'))
        
        pdf_document.close()
        return png_images_b64
    else:
        # Image directe - preprocessing et normalisation pour documents hétérogènes
        from PIL import Image, ImageOps, ImageEnhance, ImageFilter
        import io
        
        try:
            # Ouvrir l'image
            img = Image.open(file_path)
            
            # Appliquer rotation EXIF automatique
            try:
                img = ImageOps.exif_transpose(img)
            except Exception:
                pass
            
            # Détection et correction de l'orientation (pour documents à l'envers)
            # Utilise l'analyse de la distribution des pixels et des gradients
            img = detect_and_correct_orientation(img)
            
            # Normaliser le mode de couleur (RGB pour compatibilité)
            if img.mode not in ('RGB', 'L'):
                if img.mode == 'RGBA':
                    # Convertir RGBA en RGB avec fond blanc
                    background = Image.new('RGB', img.size, (255, 255, 255))
                    background.paste(img, mask=img.split()[3] if img.mode == 'RGBA' else None)
                    img = background
                else:
                    img = img.convert('RGB')
            
            # Redimensionner si trop grande (préserver le ratio)
            original_size = img.size
            if max(img.size) > max_dimension:
                ratio = max_dimension / max(img.size)
                new_size = tuple(int(dim * ratio) for dim in img.size)
                img = img.resize(new_size, Image.Resampling.LANCZOS)
                logger.debug(f"Image redimensionnée {original_size} -> {img.size}")
            
            # Amélioration adaptative de la qualité pour documents hétérogènes
            # Analyser les caractéristiques de l'image pour appliquer des corrections ciblées
            import numpy as np
            try:
                import cv2
            except ImportError:
                cv2 = None
            
            # Convertir en array pour analyse
            img_array = np.array(img.convert('RGB'))
            gray_array = np.array(img.convert('L'))
            
            # Analyser la luminosité moyenne
            brightness = np.mean(img_array)
            
            # Correction adaptative de la luminosité si trop sombre
            if brightness < 120:  # Seuil pour images sombres
                enhancer = ImageEnhance.Brightness(img)
                # Ajuster pour atteindre ~180 de luminosité, limité à 1.5x
                brightness_factor = min(180 / brightness if brightness > 0 else 1.2, 1.5)
                img = enhancer.enhance(brightness_factor)
                logger.debug(f"Correction luminosité appliquée (facteur {brightness_factor:.2f})")
                # Recalculer les arrays après correction
                img_array = np.array(img.convert('RGB'))
                gray_array = np.array(img.convert('L'))
            
            # Analyser le contraste
            contrast = np.std(gray_array)
            
            # Correction adaptative du contraste
            if contrast < 30:  # Contraste très faible (< seuil QC)
                enhancer = ImageEnhance.Contrast(img)
                # Amélioration très agressive pour contraste très faible
                # Objectif : atteindre au moins 30 (seuil QC) avec marge
                target_contrast = 35  # Légèrement au-dessus du seuil pour marge de sécurité
                contrast_factor = min(target_contrast / contrast if contrast > 0 else 1.4, 1.6)
                img = enhancer.enhance(contrast_factor)
                logger.debug(f"Correction contraste agressive appliquée (facteur {contrast_factor:.2f}, {contrast:.1f} → ~{target_contrast})")
                # Recalculer après correction
                gray_array = np.array(img.convert('L'))
            elif contrast < 50:  # Contraste faible
                enhancer = ImageEnhance.Contrast(img)
                # Amélioration agressive pour contraste faible
                contrast_factor = min(50 / contrast if contrast > 0 else 1.3, 1.5)
                img = enhancer.enhance(contrast_factor)
                logger.debug(f"Correction contraste appliquée (facteur {contrast_factor:.2f})")
                # Recalculer après correction
                gray_array = np.array(img.convert('L'))
            else:
                # Amélioration légère du contraste pour images normales
                enhancer = ImageEnhance.Contrast(img)
                img = enhancer.enhance(1.1)
            
            # Analyser la netteté (avec Laplacian si disponible)
            is_blurry = False
            if cv2 is not None:
                try:
                    laplacian_var = cv2.Laplacian(gray_array, cv2.CV_64F).var()
                    is_blurry = laplacian_var < 100  # Seuil pour images floues
                    logger.debug(f"Netteté Laplacian: {laplacian_var:.1f} (flou: {is_blurry})")
                except Exception:
                    # Fallback sur méthode alternative si Laplacian échoue
                    gradients = np.abs(np.diff(gray_array, axis=0))
                    sharpness = np.mean(gradients)
                    is_blurry = sharpness < 5.0
                    logger.debug(f"Netteté gradients: {sharpness:.1f} (flou: {is_blurry})")
            else:
                # Fallback sans OpenCV
                gradients = np.abs(np.diff(gray_array, axis=0))
                sharpness = np.mean(gradients)
                is_blurry = sharpness < 5.0
                logger.debug(f"Netteté gradients: {sharpness:.1f} (flou: {is_blurry})")
            
            # Amélioration adaptative de la netteté
            if is_blurry:
                # Amélioration agressive pour images floues
                img = img.filter(ImageFilter.UnsharpMask(radius=2, percent=200, threshold=3))
                logger.debug("Amélioration netteté agressive appliquée")
            else:
                # Amélioration légère pour images normales
                img = img.filter(ImageFilter.UnsharpMask(radius=1, percent=150, threshold=3))
            
            # Normaliser la résolution minimale (augmentée pour meilleure qualité OCR/extraction)
            min_dimension = 1200  # Augmenté de 800 à 1200 pour meilleure qualité
            if min(img.size) < min_dimension:
                # Calculer le facteur d'agrandissement nécessaire
                scale_factor = min_dimension / min(img.size)
                new_size = tuple(int(dim * scale_factor) for dim in img.size)
                # Utiliser LANCZOS pour un upscale de qualité
                img = img.resize(new_size, Image.Resampling.LANCZOS)
                logger.debug(f"Image agrandie pour atteindre résolution minimale: {img.size}")
            
            # Convertir en bytes PNG puis base64
            png_bytes = io.BytesIO()
            img.save(png_bytes, format='PNG', optimize=True)
            return [base64.b64encode(png_bytes.getvalue()).decode('utf-8')]
        
        except Exception as e:
            # Fallback : encoder directement sans preprocessing si erreur
            logger.warning(f"Erreur preprocessing image {file_path}: {e}, encodage direct")
            with open(file_path, 'rb') as f:
                image_bytes = f.read()
                return [base64.b64encode(image_bytes).decode('utf-8')]


def get_api_key(env_var_name: str = "OPENROUTER_API_KEY") -> str:
    """Récupère la clé API depuis les variables d'environnement"""
    api_key = os.getenv(env_var_name)
    if not api_key:
        raise ValueError(f"La variable d'environnement {env_var_name} n'est pas définie")
    return api_key


def ensure_dir(directory: str):
    """Crée un répertoire s'il n'existe pas"""
    Path(directory).mkdir(parents=True, exist_ok=True)


def get_file_size_kb(file_path: str) -> float:
    """Retourne la taille d'un fichier en Ko"""
    return os.path.getsize(file_path) / 1024


def format_duration(milliseconds: int) -> str:
    """Formate une durée en millisecondes en format lisible"""
    seconds = milliseconds / 1000
    if seconds < 60:
        return f"{seconds:.1f}s"
    minutes = seconds / 60
    if minutes < 60:
        return f"{minutes:.1f}min"
    hours = minutes / 60
    return f"{hours:.1f}h"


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


def calculate_cost_estimate(num_documents: int, avg_cost_per_doc: float) -> Dict[str, float]:
    """Calcule une estimation de coût"""
    return {
        "total_documents": num_documents,
        "cost_per_document": avg_cost_per_doc,
        "total_cost": num_documents * avg_cost_per_doc,
        "cost_per_participation_estimate": avg_cost_per_doc * 2.5  # Moyenne 2.5 docs/participation
    }


def normalize_text(text: str) -> str:
    """
    Normalise un texte pour comparaison.
    Gère les accents, la casse, les espaces et caractères spéciaux.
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


def normalize_address(text: str) -> str:
    """
    Normalise une adresse pour comparaison.
    Gère les abréviations courantes (AV → AVENUE, PAS → PASSAGE, etc.)
    """
    if not text:
        return ""
    
    text = str(text).strip().upper()
    
    # Dictionnaire des abréviations d'adresse
    abbreviations = {
        ' AV ': ' AVENUE ',
        ' AV.': ' AVENUE ',
        ' AV': ' AVENUE ',
        ' PAS ': ' PASSAGE ',
        ' PAS.': ' PASSAGE ',
        ' PAS': ' PASSAGE ',
        ' BD ': ' BOULEVARD ',
        ' BD.': ' BOULEVARD ',
        ' BD': ' BOULEVARD ',
        ' BLVD ': ' BOULEVARD ',
        ' BLVD.': ' BOULEVARD ',
        ' RUE ': ' RUE ',
        ' R ': ' RUE ',
        ' PL ': ' PLACE ',
        ' PL.': ' PLACE ',
        ' PL': ' PLACE ',
        ' ST ': ' SAINT ',
        ' STE ': ' SAINTE ',
        ' SS ': ' SOUS ',
        ' SS.': ' SOUS ',
    }
    
    # Remplacer les abréviations
    for abbr, full in abbreviations.items():
        text = text.replace(abbr, full)
    
    # Normaliser les espaces multiples
    text = ' '.join(text.split())
    
    return normalize_text(text)


def normalize_city(text: str) -> str:
    """
    Normalise un nom de ville pour comparaison.
    Gère les abréviations courantes (SS → SOUS, ST → SAINT, etc.)
    """
    if not text:
        return ""
    
    text = str(text).strip().upper()
    
    # Dictionnaire des abréviations de villes
    abbreviations = {
        ' SS': ' SOUS',
        ' SS.': ' SOUS',
        ' ST ': ' SAINT ',
        ' ST.': ' SAINT ',
        ' STE ': ' SAINTE ',
        ' STE.': ' SAINTE ',
    }
    
    # Remplacer les abréviations
    for abbr, full in abbreviations.items():
        text = text.replace(abbr, full)
    
    # Normaliser les espaces multiples
    text = ' '.join(text.split())
    
    return normalize_text(text)


def compare_values(value1: Any, value2: Any, field_type: str = "string") -> bool:
    """
    Compare deux valeurs selon leur type
    
    Args:
        value1: Valeur extraite
        value2: Valeur attendue
        field_type: Type de champ (string, float, date, list)
    
    Returns:
        True si les valeurs correspondent, False sinon
    """
    # Gérer les None
    if value1 is None and value2 is None:
        return True
    if value1 is None or value2 is None:
        return False
    
    if field_type == "string":
        return normalize_text(str(value1)) == normalize_text(str(value2))
    
    elif field_type == "float":
        try:
            v1 = float(value1)
            v2 = float(value2)
            # Tolérance de 0.01 pour les montants
            return abs(v1 - v2) < 0.01
        except (ValueError, TypeError):
            return False
    
    elif field_type == "date":
        # Normaliser les dates au format YYYY-MM-DD
        from datetime import datetime
        try:
            for fmt in ['%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d']:
                try:
                    d1 = datetime.strptime(str(value1), fmt).date()
                    break
                except ValueError:
                    continue
            else:
                return False
            
            for fmt in ['%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d']:
                try:
                    d2 = datetime.strptime(str(value2), fmt).date()
                    break
                except ValueError:
                    continue
            else:
                return False
            
            return d1 == d2
        except Exception:
            return False
    
    elif field_type == "list":
        try:
            list1 = set([normalize_text(str(x)) for x in value1]) if isinstance(value1, list) else {normalize_text(str(value1))}
            list2 = set([normalize_text(str(x)) for x in value2]) if isinstance(value2, list) else {normalize_text(str(value2))}
            return list1 == list2
        except Exception:
            return False
    
    else:
        return value1 == value2


def calculate_precision_recall(extracted: List[str], ground_truth: List[str]) -> Dict[str, float]:
    """
    Calcule précision et rappel pour des listes (ex: références produits)
    
    Returns:
        Dict avec precision, recall, f1_score
    """
    if not ground_truth:
        return {"precision": 1.0 if not extracted else 0.0, "recall": 1.0, "f1_score": 1.0}
    
    if not extracted:
        return {"precision": 0.0, "recall": 0.0, "f1_score": 0.0}
    
    extracted_set = set([normalize_text(x) for x in extracted])
    truth_set = set([normalize_text(x) for x in ground_truth])
    
    true_positives = len(extracted_set & truth_set)
    
    precision = true_positives / len(extracted_set) if extracted_set else 0
    recall = true_positives / len(truth_set) if truth_set else 0
    f1 = 2 * (precision * recall) / (precision + recall) if (precision + recall) > 0 else 0
    
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1_score": round(f1, 4)
    }


def print_evaluation_summary(results: Dict):
    """Affiche un résumé formaté des résultats d'évaluation"""
    print("\n" + "="*60)
    print(f"RÉSUMÉ DE L'ÉVALUATION - {results.get('campagne_id', 'N/A')}")
    print("="*60)
    print(f"Modèle utilisé: {results.get('modele_utilise', 'N/A')}")
    print(f"Documents traités: {results.get('nombre_documents_total', 0)}")
    print(f"Taux d'exploitabilité: {results.get('taux_exploitabilite', 0):.1%}")
    print(f"Précision globale: {results.get('precision_globale', 0):.1%}")
    print(f"Coût moyen/document: {results.get('cout_moyen_par_document', 0):.4f}€")
    print(f"Temps total: {format_duration(results.get('temps_traitement_total_ms', 0))}")
    print("="*60 + "\n")
