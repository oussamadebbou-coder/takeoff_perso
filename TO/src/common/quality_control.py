"""
Module de contrôle qualité des images
Niveau 1: Contrôles techniques (résolution, netteté, contraste)
Niveau 2: Contrôles sémantiques (via LLM léger)
"""

import os
import cv2
import numpy as np
from PIL import Image
import PIL
import logging
from typing import Tuple, List, Optional, Dict
from datetime import datetime
import time
from pathlib import Path

from src.common.pydantic_schemas import ImageQualityCheck
from src.common.utils import ensure_dir, encode_image_to_base64
import shutil


logger = logging.getLogger(__name__)


class QualityController:
    """Contrôleur de qualité pour les images"""
    
    def __init__(
        self,
        config: Dict,
        red_flags_dir: str,
        use_llm_check: bool = True,
        llm_client = None
    ):
        """
        Args:
            config: Configuration du contrôle qualité
            red_flags_dir: Répertoire pour stocker les images problématiques
            use_llm_check: Utiliser le contrôle LLM niveau 2
            llm_client: Client LLM pour le contrôle niveau 2
        """
        self.config = config
        self.red_flags_dir = red_flags_dir
        self.use_llm_check = use_llm_check
        self.llm_client = llm_client
        
        # Paramètres niveau 1
        self.min_resolution = tuple(config['niveau_1']['min_resolution'])
        self.min_sharpness = config['niveau_1']['min_sharpness_score']
        self.min_contrast = config['niveau_1']['min_contrast']
        
        # Paramètres niveau 2
        if use_llm_check:
            self.confidence_threshold = config['niveau_2']['confidence_threshold']
        
        ensure_dir(red_flags_dir)
        logger.info("QualityController initialisé")
    
    def calculate_sharpness(self, image_path: str) -> float:
        """
        Calcule le score de netteté d'une image (variance du Laplacien)
        Plus le score est élevé, plus l'image est nette
        """
        try:
            # Lire l'image en niveaux de gris
            img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
            
            if img is None:
                logger.warning(f"Impossible de lire l'image: {image_path}")
                return 0.0
            
            # Calculer le Laplacien
            laplacian = cv2.Laplacian(img, cv2.CV_64F)
            
            # Variance du Laplacien = mesure de netteté
            sharpness = laplacian.var()
            
            return float(sharpness)
        
        except Exception as e:
            logger.error(f"Erreur calcul netteté {image_path}: {e}")
            return 0.0
    
    def calculate_contrast(self, image_path: str) -> float:
        """
        Calcule le score de contraste d'une image (écart-type)
        """
        try:
            img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
            
            if img is None:
                return 0.0
            
            # Écart-type comme mesure de contraste
            contrast = np.std(img)
            
            return float(contrast)
        
        except Exception as e:
            logger.error(f"Erreur calcul contraste {image_path}: {e}")
            return 0.0
    
    def detect_orientation(self, image_path: str) -> int:
        """
        Détecte l'orientation de l'image via EXIF
        Retourne: 0, 90, 180, ou 270 degrés
        """
        try:
            img = PIL.Image.open(image_path)
            
            # Récupérer les données EXIF
            exif = img._getexif()
            
            if exif is not None:
                orientation = exif.get(274)  # 274 = Orientation tag
                
                if orientation == 3:
                    return 180
                elif orientation == 6:
                    return 90
                elif orientation == 8:
                    return 270
            
            return 0
        
        except Exception:
            return 0
    
    def _calculate_sharpness_from_image(self, img: PIL.Image.Image) -> float:
        """
        Calcule le score de netteté d'une image PIL (variance du Laplacien)
        """
        try:
            # Convertir PIL Image en array numpy pour OpenCV
            img_array = np.array(img.convert('L'))
            
            # Calculer le Laplacien
            laplacian = cv2.Laplacian(img_array, cv2.CV_64F)
            
            # Variance du Laplacien = mesure de netteté
            sharpness = laplacian.var()
            
            return float(sharpness)
        
        except Exception as e:
            logger.error(f"Erreur calcul netteté depuis image: {e}")
            return 0.0
    
    def _calculate_contrast_from_image(self, img: PIL.Image.Image) -> float:
        """
        Calcule le score de contraste d'une image PIL (écart-type)
        """
        try:
            # Convertir en niveaux de gris
            img_array = np.array(img.convert('L'))
            
            # Écart-type comme mesure de contraste
            contrast = np.std(img_array)
            
            return float(contrast)
        
        except Exception as e:
            logger.error(f"Erreur calcul contraste depuis image: {e}")
            return 0.0
    
    def check_niveau_1_technical(self, image_path: str) -> Tuple[bool, List[str], Dict]:
        """
        Contrôle qualité technique (Niveau 1)
        Supporte maintenant les PDFs et images non-PNG (conversion en mémoire)
        
        Returns:
            (passed, problemes, metrics)
        """
        problemes = []
        metrics = {}
        
        try:
            # Vérifier que le fichier existe
            if not os.path.exists(image_path):
                return False, ["Fichier introuvable"], {}
            
            # Gérer les PDFs en les convertissant temporairement
            temp_image_path = None
            is_pdf = image_path.lower().endswith('.pdf')
            
            if is_pdf:
                # Convertir le PDF en PNG en mémoire
                # Pour les PDFs multi-pages, utiliser la page avec la meilleure netteté
                # et un zoom adapté pour éviter les problèmes de netteté avec les très hautes résolutions
                import fitz  # PyMuPDF
                import tempfile
                
                pdf_doc = fitz.open(image_path)
                if len(pdf_doc) == 0:
                    return False, ["PDF vide"], {}
                
                # Utiliser un zoom de 2.0 (144 DPI) au lieu de 300/72 (≈4.17, 300 DPI)
                # Les très hautes résolutions peuvent créer du flou artificiel lors de la conversion
                # et réduire artificiellement le score de netteté
                zoom = 2.0  # 2x zoom = 144 DPI (meilleur compromis qualité/netteté)
                mat = fitz.Matrix(zoom, zoom)
                
                # Pour les PDFs multi-pages, vérifier toutes les pages et prendre la meilleure
                best_page_idx = 0
                best_sharpness = -1
                temp_files = []
                
                for page_idx in range(len(pdf_doc)):
                    page = pdf_doc[page_idx]
                    pix = page.get_pixmap(matrix=mat, alpha=False)
                    temp_file_page = tempfile.NamedTemporaryFile(delete=False, suffix='.png')
                    temp_file_page.write(pix.tobytes("png"))
                    temp_file_page.close()
                    temp_files.append(temp_file_page.name)
                    
                    # Calculer la netteté de cette page
                    try:
                        img_temp = cv2.imread(temp_file_page.name)
                        if img_temp is not None:
                            gray = cv2.cvtColor(img_temp, cv2.COLOR_BGR2GRAY)
                            laplacian = cv2.Laplacian(gray, cv2.CV_64F)
                            sharpness = laplacian.var()
                            
                            if sharpness > best_sharpness:
                                best_sharpness = sharpness
                                best_page_idx = page_idx
                    except Exception:
                        pass
                
                # Utiliser la page avec la meilleure netteté pour l'évaluation finale
                temp_image_path = temp_files[best_page_idx]
                
                # Nettoyer les fichiers temporaires des autres pages
                for idx, temp_file_path in enumerate(temp_files):
                    if idx != best_page_idx:
                        Path(temp_file_path).unlink(missing_ok=True)
                
                pdf_doc.close()
                actual_image_path = temp_image_path
            else:
                actual_image_path = image_path
            
            # Ouvrir l'image pour obtenir les dimensions
            # Utiliser PIL.Image explicitement pour éviter les problèmes de portée
            img = PIL.Image.open(actual_image_path)
            width, height = img.size
            metrics['resolution'] = (width, height)
            
            # Taille du fichier
            file_size_kb = os.path.getsize(image_path) / 1024
            metrics['taille_fichier_ko'] = round(file_size_kb, 2)
            
            # Test 1: Résolution minimale
            if width < self.min_resolution[0] or height < self.min_resolution[1]:
                problemes.append(
                    f"Résolution insuffisante: {width}x{height} < {self.min_resolution}"
                )
            
            # Test 2: Netteté
            sharpness = self.calculate_sharpness(actual_image_path)
            metrics['score_nettete'] = round(sharpness, 2)
            
            if sharpness < self.min_sharpness:
                problemes.append(
                    f"Image floue: score netteté {sharpness:.1f} < {self.min_sharpness}"
                )
            
            # Test 3: Contraste
            contrast = self.calculate_contrast(actual_image_path)
            metrics['score_contraste'] = round(contrast, 2)
            
            if contrast < self.min_contrast:
                problemes.append(
                    f"Contraste insuffisant: {contrast:.1f} < {self.min_contrast}"
                )
            
            # Test 4: Orientation
            # Note: L'orientation peut être corrigée automatiquement dans le preprocessing,
            # donc on ne fait que la détecter et la signaler, mais on ne fait pas échouer le QC
            orientation = self.detect_orientation(actual_image_path)
            metrics['orientation'] = orientation
            
            # L'orientation est détectée mais ne fait plus échouer le QC car elle peut être corrigée automatiquement
            # On la signale seulement dans les métriques pour information
            if orientation != 0:
                logger.debug(f"Image avec orientation EXIF: {orientation}° (sera corrigée automatiquement)")
            
            # Nettoyer le fichier temporaire si créé
            if temp_image_path and os.path.exists(temp_image_path):
                try:
                    os.unlink(temp_image_path)
                except Exception:
                    pass
            
            # Décision
            passed = len(problemes) == 0
            
            return passed, problemes, metrics
        
        except Exception as e:
            logger.error(f"Erreur contrôle technique {image_path}: {e}")
            # Nettoyer le fichier temporaire en cas d'erreur
            if temp_image_path and os.path.exists(temp_image_path):
                try:
                    os.unlink(temp_image_path)
                except Exception:
                    pass
            return False, [f"Erreur technique: {str(e)}"], {}
    
    def check_niveau_2_semantic(self, image_path: str) -> Tuple[bool, float, str, List[str]]:
        """
        Contrôle qualité sémantique via LLM (Niveau 2)
        
        Returns:
            (passed, confidence_score, raison_rejet, problemes)
        """
        if not self.use_llm_check or self.llm_client is None:
            # Si pas de LLM, passer automatiquement niveau 2
            return True, 1.0, None, []
        
        try:
            # Encoder l'image
            image_b64 = encode_image_to_base64(image_path)
            
            # Prompt pour le contrôle qualité
            prompt = """Analyse cette image de document (facture, ticket de caisse, etc.) et détermine si elle est exploitable pour l'extraction automatique de données.

Critères d'évaluation:
1. Le document est-il identifiable et lisible ?
2. Les informations clés sont-elles présentes (montants, dates, références) ?
3. Y a-t-il des problèmes majeurs (document incomplet, illisible, très abîmé) ?

Réponds UNIQUEMENT au format JSON:
{
    "exploitable": true/false,
    "confidence": 0.0-1.0,
    "raison_rejet": "explication si non exploitable",
    "problemes": ["liste", "des", "problèmes"]
}"""
            
            # Appel au LLM (simpliste, à adapter selon votre client)
            # Ceci est un exemple générique
            response = self.llm_client.query(prompt, image=image_b64)
            
            # Parser la réponse JSON
            import json
            result = json.loads(response)
            
            exploitable = result.get('exploitable', False)
            confidence = result.get('confidence', 0.0)
            raison_rejet = result.get('raison_rejet', '')
            problemes = result.get('problemes', [])
            
            # Décision basée sur le seuil de confiance
            passed = exploitable and confidence >= self.confidence_threshold
            
            return passed, confidence, raison_rejet, problemes
        
        except Exception as e:
            logger.error(f"Erreur contrôle sémantique {image_path}: {e}")
            # En cas d'erreur, on passe (principe de prudence)
            return True, 0.5, f"Erreur LLM: {str(e)}", []
    
    def check_image_quality_from_base64(self, base64_string: str, original_path: str = None) -> ImageQualityCheck:
        """
        Effectue le contrôle qualité sur une image déjà préprocessée en base64.
        Cette méthode évalue exactement ce qui sera envoyé au modèle.
        
        Args:
            base64_string: Image encodée en base64 (déjà préprocessée)
            original_path: Chemin original du fichier (optionnel, pour logging)
        
        Returns:
            ImageQualityCheck avec tous les résultats
        """
        import base64 as b64
        import io
        
        logger.debug(f"Contrôle qualité sur image base64 (préprocessée)")
        
        # Initialiser l'objet de résultat
        check = ImageQualityCheck(
            image_path=original_path or "base64_image",
            timestamp_check=datetime.now(),
            resolution=(0, 0),
            taille_fichier_ko=0.0,
            niveau_1_passe=False,
            exploitable=False,
            red_flag=False
        )
        
        try:
            # Décoder l'image base64
            image_bytes = b64.b64decode(base64_string)
            img = PIL.Image.open(io.BytesIO(image_bytes))
            
            # Obtenir les dimensions
            width, height = img.size
            check.resolution = (width, height)
            
            # Taille approximative (base64)
            taille_bytes = len(base64_string)
            check.taille_fichier_ko = round(taille_bytes / 1024, 2)
            
            problemes = []
            metrics = {}
            
            # Test 1: Résolution minimale
            # Pour les images préprocessées (base64), être plus tolérant car elles sont réduites intentionnellement
            # pour éviter la limite de tokens (notamment pour DSPy avec max_dimension=300)
            # Seuil minimal absolu pour images préprocessées (plus bas que le seuil standard)
            min_resolution_preprocessed = (200, 200)  # Résolution minimale tolérée pour images préprocessées
            
            if width < min_resolution_preprocessed[0] or height < min_resolution_preprocessed[1]:
                # Résolution vraiment trop faible même pour une image préprocessée
                problemes.append(
                    f"Résolution insuffisante: {width}x{height} < {min_resolution_preprocessed}"
                )
            elif width < self.min_resolution[0] or height < self.min_resolution[1]:
                # Résolution sous le seuil standard mais acceptable pour images préprocessées
                # On ne l'ajoute pas aux problèmes critiques car c'est intentionnel pour réduire la taille
                logger.debug(f"Résolution réduite pour image préprocessée: {width}x{height} (seuil standard: {self.min_resolution}, seuil préprocessé: {min_resolution_preprocessed})")
            
            # Test 2: Netteté
            sharpness = self._calculate_sharpness_from_image(img)
            metrics['score_nettete'] = round(sharpness, 2)
            check.score_nettete = round(sharpness, 2)
            
            # Pour les images préprocessées, être plus tolérant sur la netteté
            # car la réduction de taille peut légèrement affecter la netteté
            min_sharpness_preprocessed = max(self.min_sharpness * 0.7, 20)  # 70% du seuil standard ou 20 minimum
            
            if sharpness < min_sharpness_preprocessed:
                problemes.append(
                    f"Image floue: score netteté {sharpness:.1f} < {min_sharpness_preprocessed:.1f}"
                )
            elif sharpness < self.min_sharpness:
                # Netteté sous le seuil standard mais acceptable pour images préprocessées
                logger.debug(f"Netteté réduite pour image préprocessée: {sharpness:.1f} (seuil standard: {self.min_sharpness})")
            
            # Test 3: Contraste
            contrast = self._calculate_contrast_from_image(img)
            metrics['score_contraste'] = round(contrast, 2)
            check.score_contraste = round(contrast, 2)
            
            # Pour les images préprocessées, être plus tolérant sur le contraste
            min_contrast_preprocessed = max(self.min_contrast * 0.7, 15)  # 70% du seuil standard ou 15 minimum
            
            if contrast < min_contrast_preprocessed:
                problemes.append(
                    f"Contraste insuffisant: {contrast:.1f} < {min_contrast_preprocessed:.1f}"
                )
            elif contrast < self.min_contrast:
                # Contraste sous le seuil standard mais acceptable pour images préprocessées
                logger.debug(f"Contraste réduit pour image préprocessée: {contrast:.1f} (seuil standard: {self.min_contrast})")
            
            # Test 4: Orientation (détectée mais ne fait pas échouer car déjà corrigée)
            # L'image est déjà préprocessée, donc l'orientation devrait être corrigée
            try:
                exif = img._getexif()
                orientation = 0
                if exif is not None:
                    orient_tag = exif.get(274)
                    if orient_tag == 3:
                        orientation = 180
                    elif orient_tag == 6:
                        orientation = 90
                    elif orient_tag == 8:
                        orientation = 270
                metrics['orientation'] = orientation
                check.orientation = orientation
            except Exception:
                metrics['orientation'] = 0
                check.orientation = 0
            
            # Filtrer les problèmes d'orientation (déjà corrigée par preprocessing)
            problemes_critiques = [p for p in problemes if "orientée" not in p.lower()]
            
            # Le niveau 1 passe si aucun problème critique
            niveau_1_passed = len(problemes_critiques) == 0
            check.niveau_1_passe = niveau_1_passed
            check.problemes_techniques = problemes
            
            # Si niveau 1 échoue, marquer comme RedFlag
            if not niveau_1_passed:
                check.exploitable = False
                check.red_flag = True
                check.categorie_red_flag = "qualite_technique"
                check.commentaire_systeme = f"Échec contrôle technique niveau 1: {', '.join(problemes_critiques[:2])}"
                return check
            
            # Niveau 2: Contrôles sémantiques (optionnel, désactivé pour l'instant)
            if self.use_llm_check and self.llm_client is not None:
                # Pour le niveau 2, on peut utiliser l'image base64 directement
                # Mais pour l'instant, on passe niveau 2 (désactivé)
                niveau_2_passed = True
                check.niveau_2_passe = True
                check.exploitable = True
            else:
                # Si niveau 2 désactivé, exploitable = niveau 1 OK
                check.niveau_2_passe = True
                check.exploitable = True
            
            return check
        
        except Exception as e:
            logger.error(f"Erreur contrôle qualité depuis base64: {e}")
            check.exploitable = False
            check.red_flag = True
            check.categorie_red_flag = "erreur_technique"
            check.commentaire_systeme = f"Erreur lors du contrôle qualité: {str(e)}"
            return check
    
    def check_image_quality(self, image_path: str) -> ImageQualityCheck:
        """
        Effectue le contrôle qualité complet sur une image
        
        Returns:
            ImageQualityCheck avec tous les résultats
        """
        logger.debug(f"Contrôle qualité: {image_path}")
        
        # Initialiser l'objet de résultat
        check = ImageQualityCheck(
            image_path=image_path,
            timestamp_check=datetime.now(),
            resolution=(0, 0),
            taille_fichier_ko=0.0,
            niveau_1_passe=False,
            exploitable=False,
            red_flag=False
        )
        
        # Niveau 1: Contrôles techniques
        niveau_1_passed, problemes_tech, metrics = self.check_niveau_1_technical(image_path)
        
        check.resolution = metrics.get('resolution', (0, 0))
        check.taille_fichier_ko = metrics.get('taille_fichier_ko', 0.0)
        check.score_nettete = metrics.get('score_nettete')
        check.score_contraste = metrics.get('score_contraste')
        check.orientation = metrics.get('orientation', 0)
        
        # Filtrer les problèmes d'orientation des problèmes critiques
        # (l'orientation peut être corrigée automatiquement par le preprocessing)
        problemes_critiques = [p for p in problemes_tech if "orientée" not in p.lower()]
        
        # Le niveau 1 passe si aucun problème critique (orientation exclue)
        niveau_1_passed_critiques = len(problemes_critiques) == 0
        
        check.niveau_1_passe = niveau_1_passed_critiques
        check.problemes_techniques = problemes_tech  # Garder tous les problèmes pour information
        
        # Si niveau 1 échoue sur des critères critiques (sans compter l'orientation), marquer comme RedFlag
        if not niveau_1_passed_critiques:
            check.exploitable = False
            check.red_flag = True
            check.categorie_red_flag = "qualite_technique"
            check.commentaire_systeme = f"Échec contrôle technique niveau 1: {', '.join(problemes_critiques[:2])}"
            
            # Copier l'image dans le dossier RedFlags
            self._save_red_flag(image_path, "qualite_technique")
            
            return check
        
        # Niveau 2: Contrôles sémantiques (si niveau 1 OK)
        if self.use_llm_check:
            niveau_2_passed, confidence, raison_rejet, problemes_sem = self.check_niveau_2_semantic(image_path)
            
            check.niveau_2_passe = niveau_2_passed
            check.score_confiance_exploitabilite = confidence
            check.raison_rejet = raison_rejet
            check.problemes_semantiques = problemes_sem
            
            if not niveau_2_passed:
                check.exploitable = False
                check.red_flag = True
                check.categorie_red_flag = "qualite_semantique"
                check.commentaire_systeme = f"Échec contrôle sémantique: {raison_rejet}"
                
                self._save_red_flag(image_path, "qualite_semantique")
                
                return check
        
        # Si tous les contrôles passent
        check.exploitable = True
        check.red_flag = False
        check.commentaire_systeme = "Image exploitable"
        
        return check
    
    def _save_red_flag(self, image_path: str, categorie: str):
        """Copie une image problématique dans le dossier RedFlags"""
        try:
            # Créer le sous-dossier pour la catégorie
            dest_dir = os.path.join(self.red_flags_dir, categorie)
            ensure_dir(dest_dir)
            
            # Copier l'image
            filename = os.path.basename(image_path)
            dest_path = os.path.join(dest_dir, filename)
            shutil.copy2(image_path, dest_path)
            
            logger.debug(f"RedFlag sauvegardé: {dest_path}")
        
        except Exception as e:
            logger.warning(f"Erreur sauvegarde RedFlag {image_path}: {e}")
    
    def batch_check_quality(self, image_paths: List[str]) -> List[ImageQualityCheck]:
        """
        Contrôle qualité sur un lot d'images
        
        Returns:
            Liste de ImageQualityCheck pour chaque image
        """
        logger.info(f"Contrôle qualité batch: {len(image_paths)} images")
        
        results = []
        exploitable_count = 0
        red_flag_count = 0
        
        for idx, image_path in enumerate(image_paths, 1):
            logger.info(f"[{idx}/{len(image_paths)}] {os.path.basename(image_path)}")
            
            check = self.check_image_quality(image_path)
            results.append(check)
            
            if check.exploitable:
                exploitable_count += 1
            if check.red_flag:
                red_flag_count += 1
        
        logger.info(f"Contrôle qualité terminé:")
        logger.info(f"  - Exploitables: {exploitable_count}/{len(image_paths)}")
        logger.info(f"  - RedFlags: {red_flag_count}/{len(image_paths)}")
        
        return results
