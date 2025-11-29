"""
Module de preprocessing : Conversion des documents en PNG standardisé
Gère PDF (mono et multi-pages) et images
"""

import os
from pathlib import Path
from typing import List, Dict, Optional
from PIL import Image
import fitz  # PyMuPDF
import logging
from datetime import datetime

from src.common.pydantic_schemas import DocumentInfo
from src.common.utils import ensure_dir, get_file_size_kb, save_json


logger = logging.getLogger(__name__)


class DocumentConverter:
    """Convertit tous les documents en PNG standardisé"""
    
    def __init__(
        self, 
        output_dir: str,
        dpi: int = 300,
        normalize: bool = True,
        max_dimension: int = 4096,
        optimize_png: bool = True,
        fast_mode: bool = False
    ):
        """
        Args:
            output_dir: Répertoire de sortie pour les PNG
            dpi: Résolution DPI pour la conversion (300 par défaut, peut être réduit à 200-250 pour évaluation)
            normalize: Normaliser les images (orientation, mode couleur)
            max_dimension: Dimension maximale (pour éviter images trop grandes)
            optimize_png: Optimiser les PNG (False pour accélérer, True pour réduire taille)
            fast_mode: Mode rapide (dpi=200, normalize=True, optimize_png=False, max_dimension=2048)
        """
        self.output_dir = output_dir
        
        # Mode rapide pour évaluation : prioritise la vitesse (mais garde la normalisation)
        if fast_mode:
            self.dpi = 250  # Augmenté de 200 à 250 pour éviter les problèmes de qualité
            self.normalize = True  # Toujours normaliser pour éviter les problèmes d'orientation
            self.max_dimension = 3072  # Augmenté de 2048 à 3072 pour éviter les timeouts
            self.optimize_png = False
            logger.info("⚡ Mode rapide activé (dpi=250, max_dim=3072, normalisation conservée)")
        else:
            self.dpi = dpi
            self.normalize = normalize
            self.max_dimension = max_dimension
            self.optimize_png = optimize_png
        
        self.conversion_log = []
        
        ensure_dir(output_dir)
        logger.info(f"DocumentConverter initialisé: output_dir={output_dir}, dpi={self.dpi}, "
                   f"normalize={self.normalize}, optimize={self.optimize_png}, max_dim={self.max_dimension}")
    
    def is_pdf(self, file_path: str) -> bool:
        """Vérifie si le fichier est un PDF"""
        return file_path.lower().endswith('.pdf')
    
    def is_image(self, file_path: str) -> bool:
        """Vérifie si le fichier est une image"""
        image_extensions = ['.jpg', '.jpeg', '.png', '.webp', '.tiff', '.bmp']
        return any(file_path.lower().endswith(ext) for ext in image_extensions)
    
    def convert_pdf_to_png_pages(
        self, 
        pdf_path: str, 
        document_id: str
    ) -> List[str]:
        """
        Convertit chaque page d'un PDF en PNG séparé
        
        Args:
            pdf_path: Chemin vers le PDF
            document_id: Identifiant unique du document
        
        Returns:
            Liste des chemins vers les PNG générés
        """
        logger.info(f"Conversion PDF: {pdf_path}")
        
        png_pages = []
        
        try:
            # Ouvrir le PDF avec PyMuPDF
            pdf_document = fitz.open(pdf_path)
            num_pages = pdf_document.page_count
            
            logger.info(f"PDF contient {num_pages} page(s)")
            
            for page_num in range(num_pages):
                page = pdf_document[page_num]
                
                # Calculer le facteur de zoom pour obtenir le DPI souhaité
                zoom = self.dpi / 72  # 72 DPI par défaut
                mat = fitz.Matrix(zoom, zoom)
                
                # Rendre la page en image
                pix = page.get_pixmap(matrix=mat, alpha=False)
                
                # Nom du fichier de sortie
                if num_pages == 1:
                    output_filename = f"{document_id}.png"
                else:
                    output_filename = f"{document_id}_page_{page_num + 1}.png"
                
                output_path = os.path.join(self.output_dir, output_filename)
                
                # Convertir pixmap en PIL Image pour normalisation et redimensionnement
                from PIL import Image as PILImage, ImageOps
                import io
                
                # Convertir pixmap en bytes puis en PIL Image
                img_data = pix.tobytes("png")
                img = PILImage.open(io.BytesIO(img_data))
                
                # Appliquer rotation EXIF si nécessaire (AVANT redimensionnement)
                if self.normalize:
                    try:
                        img = ImageOps.exif_transpose(img)
                    except Exception:
                        pass
                
                # Redimensionner si trop grande (après rotation EXIF)
                if max(img.size) > self.max_dimension:
                    ratio = self.max_dimension / max(img.size)
                    new_size = tuple(int(dim * ratio) for dim in img.size)
                    img = img.resize(new_size, Image.Resampling.LANCZOS)
                    logger.debug(f"Page redimensionnée: {img.size}")
                
                # Convertir en RGB si nécessaire (après redimensionnement)
                if self.normalize and img.mode != 'RGB':
                    img = img.convert('RGB')
                elif not self.normalize and img.mode != 'RGB':
                    img = img.convert('RGB')  # Toujours RGB pour compatibilité
                
                # Sauvegarder avec optimisation optionnelle
                img.save(output_path, 'PNG', optimize=self.optimize_png)
                
                png_pages.append(output_path)
                logger.debug(f"Page {page_num + 1}/{num_pages} convertie: {output_filename}")
            
            pdf_document.close()
            
            logger.info(f"✓ PDF converti: {num_pages} page(s) → {len(png_pages)} PNG")
            return png_pages
        
        except Exception as e:
            logger.error(f"✗ Erreur conversion PDF {pdf_path}: {e}")
            raise
    
    def convert_image_to_png(
        self, 
        image_path: str, 
        document_id: str
    ) -> str:
        """
        Convertit une image (JPG, etc.) en PNG standardisé
        
        Args:
            image_path: Chemin vers l'image source
            document_id: Identifiant unique du document
        
        Returns:
            Chemin vers le PNG généré
        """
        logger.info(f"Conversion image: {image_path}")
        
        try:
            # Ouvrir l'image
            img = Image.open(image_path)
            
            # Nom du fichier de sortie
            output_filename = f"{document_id}.png"
            output_path = os.path.join(self.output_dir, output_filename)
            
            # Appliquer la rotation EXIF si nécessaire (AVANT redimensionnement)
            if self.normalize:
                try:
                    from PIL import ImageOps
                    img = ImageOps.exif_transpose(img)
                except Exception:
                    pass
            
            # Redimensionner si trop grande (après rotation EXIF)
            if max(img.size) > self.max_dimension:
                ratio = self.max_dimension / max(img.size)
                new_size = tuple(int(dim * ratio) for dim in img.size)
                img = img.resize(new_size, Image.Resampling.LANCZOS)
                logger.debug(f"Image redimensionnée: {img.size}")
            
            # Convertir en RGB si nécessaire (après redimensionnement, pour garantir RGB)
            if img.mode != 'RGB':
                img = img.convert('RGB')
            
            # Sauvegarder en PNG (optimisation selon config)
            img.save(output_path, 'PNG', optimize=self.optimize_png)
            
            # Si normalize=True mais qu'on a déjà fait EXIF, on peut skip la normalisation complète
            # car on a déjà converti en RGB et fait EXIF dans la boucle principale
            
            logger.info(f"✓ Image convertie: {output_filename}")
            return output_path
        
        except Exception as e:
            logger.error(f"✗ Erreur conversion image {image_path}: {e}")
            raise
    
    def normalize_png(self, png_path: str):
        """
        Normalise un PNG existant:
        - Mode couleur RGB
        - Correction d'orientation si EXIF présent
        - Optimisation
        """
        try:
            img = Image.open(png_path)
            
            # Appliquer la rotation EXIF si présente
            try:
                from PIL import ImageOps
                img = ImageOps.exif_transpose(img)
            except Exception:
                pass
            
            # Convertir en RGB
            if img.mode != 'RGB':
                img = img.convert('RGB')
            
            # Sauvegarder avec optimisation
            img.save(png_path, 'PNG', optimize=True)
            
        except Exception as e:
            logger.warning(f"Avertissement normalisation {png_path}: {e}")
    
    def convert_document(
        self, 
        file_path: str, 
        document_id: str,
        participation_id: str,
        campagne_id: str,
        type_document: str
    ) -> DocumentInfo:
        """
        Convertit un document en PNG (gère PDF et images)
        
        Args:
            file_path: Chemin vers le document original
            document_id: Identifiant unique
            participation_id: ID de la participation
            campagne_id: ID de la campagne
            type_document: Type de document
        
        Returns:
            DocumentInfo avec les chemins vers les PNG générés
        """
        logger.info(f"Conversion document: {document_id}")
        
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"Fichier non trouvé: {file_path}")
        
        # Détecter le type de fichier
        if self.is_pdf(file_path):
            pages_png = self.convert_pdf_to_png_pages(file_path, document_id)
            format_original = "pdf"
            mode = "multi_images" if len(pages_png) > 1 else "single_image"
        
        elif self.is_image(file_path):
            png = self.convert_image_to_png(file_path, document_id)
            pages_png = [png]
            format_original = Path(file_path).suffix[1:]  # Extension sans le point
            mode = "single_image"
        
        else:
            raise ValueError(f"Format de fichier non supporté: {file_path}")
        
        # Créer l'objet DocumentInfo
        doc_info = DocumentInfo(
            document_id=document_id,
            participation_id=participation_id,
            campagne_id=campagne_id,
            type_document=type_document,
            fichier_original=file_path,
            format_original=format_original,
            nombre_pages=len(pages_png),
            png_paths=pages_png,
            mode_extraction=mode,
            date_conversion=datetime.now()
        )
        
        # Logger pour traçabilité
        self.conversion_log.append(doc_info.dict())
        
        return doc_info
    
    def batch_convert_documents(
        self,
        documents_info: List[Dict]
    ) -> List[DocumentInfo]:
        """
        Convertit un lot de documents
        
        Args:
            documents_info: Liste de dicts avec file_path, document_id, etc.
        
        Returns:
            Liste de DocumentInfo pour tous les documents convertis
        """
        logger.info(f"Conversion batch: {len(documents_info)} documents")
        
        converted_docs = []
        errors = []
        
        for idx, doc_info in enumerate(documents_info, 1):
            try:
                logger.info(f"[{idx}/{len(documents_info)}] {doc_info['document_id']}")
                
                doc = self.convert_document(
                    file_path=doc_info['file_path'],
                    document_id=doc_info['document_id'],
                    participation_id=doc_info['participation_id'],
                    campagne_id=doc_info['campagne_id'],
                    type_document=doc_info['type_document']
                )
                
                converted_docs.append(doc)
                
            except Exception as e:
                logger.error(f"✗ Erreur document {doc_info['document_id']}: {e}")
                errors.append({
                    "document_id": doc_info['document_id'],
                    "error": str(e)
                })
        
        logger.info(f"Conversion terminée: {len(converted_docs)}/{len(documents_info)} réussies")
        
        if errors:
            logger.warning(f"{len(errors)} erreurs de conversion")
        
        return converted_docs
    
    def save_conversion_mapping(self, output_file: str, campagne_id: str):
        """
        Sauvegarde le mapping de conversion en JSON
        
        Args:
            output_file: Chemin du fichier de sortie
            campagne_id: ID de la campagne
        """
        mapping = {
            "campagne": campagne_id,
            "date_conversion": datetime.now().isoformat(),
            "parametres": {
                "dpi": self.dpi,
                "normalize": self.normalize,
                "max_dimension": self.max_dimension
            },
            "documents": self.conversion_log,
            "statistiques": {
                "total_documents_originaux": len(self.conversion_log),
                "total_png_generes": sum(len(doc.get('pages_png', [])) for doc in self.conversion_log),
                "pdf_multi_pages": sum(1 for doc in self.conversion_log if doc.get('nombre_pages', 0) > 1),
            }
        }
        
        save_json(mapping, output_file)
        logger.info(f"Mapping de conversion sauvegardé: {output_file}")
