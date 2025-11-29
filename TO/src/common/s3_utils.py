"""
Utilitaires pour charger les documents depuis S3
Supporte boto3 et s3fs pour compatibilité maximale
"""

import os
import logging
from pathlib import Path
from typing import Optional, Union
import tempfile

logger = logging.getLogger(__name__)

# Essayer d'importer boto3 ou s3fs
try:
    import boto3
    HAS_BOTO3 = True
except ImportError:
    HAS_BOTO3 = False
    logger.warning("boto3 non disponible, utilisation de s3fs si disponible")

try:
    import s3fs
    HAS_S3FS = True
except ImportError:
    HAS_S3FS = False
    logger.warning("s3fs non disponible, chargement S3 impossible")


class S3DocumentLoader:
    """Chargeur de documents depuis S3"""
    
    def __init__(
        self,
        bucket_name: str,
        s3_prefix: str = "",
        aws_access_key_id: Optional[str] = None,
        aws_secret_access_key: Optional[str] = None,
        aws_region: str = "eu-west-1",
        endpoint_url: Optional[str] = None
    ):
        """
        Initialise le chargeur S3
        
        Args:
            bucket_name: Nom du bucket S3
            s3_prefix: Préfixe dans le bucket (ex: "campaigns/")
            aws_access_key_id: Clé d'accès AWS (ou depuis env AWS_ACCESS_KEY_ID)
            aws_secret_access_key: Clé secrète AWS (ou depuis env AWS_SECRET_ACCESS_KEY)
            aws_region: Région AWS
            endpoint_url: URL endpoint personnalisé (pour MinIO, etc.)
        """
        self.bucket_name = bucket_name
        self.s3_prefix = s3_prefix.rstrip('/')
        self.aws_region = aws_region
        
        # Récupérer les credentials depuis l'environnement si non fournis
        self.aws_access_key_id = aws_access_key_id or os.getenv('AWS_ACCESS_KEY_ID')
        self.aws_secret_access_key = aws_secret_access_key or os.getenv('AWS_SECRET_ACCESS_KEY')
        self.endpoint_url = endpoint_url or os.getenv('AWS_S3_ENDPOINT_URL')
        
        # Initialiser le client S3
        self._init_s3_client()
    
    def _init_s3_client(self):
        """Initialise le client S3 (boto3 ou s3fs)"""
        if HAS_BOTO3:
            try:
                self.s3_client = boto3.client(
                    's3',
                    aws_access_key_id=self.aws_access_key_id,
                    aws_secret_access_key=self.aws_secret_access_key,
                    region_name=self.aws_region,
                    endpoint_url=self.endpoint_url
                )
                self.use_boto3 = True
                logger.info(f"S3 client initialisé (boto3) - bucket: {self.bucket_name}")
                return
            except Exception as e:
                logger.warning(f"Erreur initialisation boto3: {e}, tentative s3fs...")
        
        if HAS_S3FS:
            try:
                self.fs = s3fs.S3FileSystem(
                    key=self.aws_access_key_id,
                    secret=self.aws_secret_access_key,
                    endpoint_url=self.endpoint_url
                )
                self.use_boto3 = False
                logger.info(f"S3 filesystem initialisé (s3fs) - bucket: {self.bucket_name}")
                return
            except Exception as e:
                logger.error(f"Erreur initialisation s3fs: {e}")
        
        raise RuntimeError(
            "Impossible d'initialiser S3. Installez boto3 ou s3fs:\n"
            "  pip install boto3\n"
            "  ou\n"
            "  pip install s3fs"
        )
    
    def _get_s3_key(self, filename: str, campaign: Optional[str] = None) -> str:
        """
        Construit la clé S3 complète
        
        Args:
            filename: Nom du fichier
            campaign: Nom de la campagne (optionnel, pour structurer le bucket)
        
        Returns:
            Clé S3 complète (ex: "campaigns/beko/document.jpg")
        """
        parts = []
        if self.s3_prefix:
            parts.append(self.s3_prefix)
        if campaign:
            parts.append(campaign)
        parts.append(filename)
        return '/'.join(parts)
    
    def file_exists(self, filename: str, campaign: Optional[str] = None) -> bool:
        """Vérifie si un fichier existe dans S3"""
        s3_key = self._get_s3_key(filename, campaign)
        
        try:
            if self.use_boto3:
                self.s3_client.head_object(Bucket=self.bucket_name, Key=s3_key)
                return True
            else:
                s3_path = f"{self.bucket_name}/{s3_key}"
                return self.fs.exists(s3_path)
        except Exception as e:
            logger.debug(f"Fichier {s3_key} non trouvé dans S3: {e}")
            return False
    
    def download_to_local(
        self,
        filename: str,
        campaign: Optional[str] = None,
        local_path: Optional[Union[str, Path]] = None
    ) -> Path:
        """
        Télécharge un fichier depuis S3 vers un fichier local temporaire ou spécifié
        
        Args:
            filename: Nom du fichier dans S3
            campaign: Nom de la campagne
            local_path: Chemin local où sauvegarder (optionnel, sinon fichier temporaire)
        
        Returns:
            Chemin vers le fichier local téléchargé
        """
        s3_key = self._get_s3_key(filename, campaign)
        
        # Créer un fichier temporaire si aucun chemin spécifié
        if local_path is None:
            suffix = Path(filename).suffix
            temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
            local_path = temp_file.name
            temp_file.close()
        
        local_path = Path(local_path)
        local_path.parent.mkdir(parents=True, exist_ok=True)
        
        try:
            if self.use_boto3:
                self.s3_client.download_file(
                    self.bucket_name,
                    s3_key,
                    str(local_path)
                )
            else:
                s3_path = f"{self.bucket_name}/{s3_key}"
                self.fs.download(s3_path, str(local_path))
            
            logger.debug(f"Fichier téléchargé depuis S3: {s3_key} → {local_path}")
            return local_path
        
        except Exception as e:
            logger.error(f"Erreur téléchargement S3 {s3_key}: {e}")
            if local_path.exists() and str(local_path).startswith(tempfile.gettempdir()):
                try:
                    local_path.unlink()
                except:
                    pass
            raise
    
    def download_to_memory(self, filename: str, campaign: Optional[str] = None) -> bytes:
        """
        Télécharge un fichier depuis S3 en mémoire
        
        Args:
            filename: Nom du fichier dans S3
            campaign: Nom de la campagne
        
        Returns:
            Contenu du fichier en bytes
        """
        s3_key = self._get_s3_key(filename, campaign)
        
        try:
            if self.use_boto3:
                response = self.s3_client.get_object(Bucket=self.bucket_name, Key=s3_key)
                return response['Body'].read()
            else:
                s3_path = f"{self.bucket_name}/{s3_key}"
                with self.fs.open(s3_path, 'rb') as f:
                    return f.read()
        
        except Exception as e:
            logger.error(f"Erreur téléchargement S3 en mémoire {s3_key}: {e}")
            raise
    
    def list_files(self, campaign: Optional[str] = None, pattern: str = "*") -> list:
        """
        Liste les fichiers dans S3
        
        Args:
            campaign: Nom de la campagne
            pattern: Pattern de recherche (ex: "*.jpg")
        
        Returns:
            Liste des noms de fichiers
        """
        s3_prefix = self._get_s3_key("", campaign).rstrip('/')
        if s3_prefix:
            s3_prefix += '/'
        
        try:
            if self.use_boto3:
                paginator = self.s3_client.get_paginator('list_objects_v2')
                pages = paginator.paginate(Bucket=self.bucket_name, Prefix=s3_prefix)
                
                files = []
                for page in pages:
                    if 'Contents' in page:
                        for obj in page['Contents']:
                            key = obj['Key']
                            filename = key.replace(s3_prefix, '')
                            if filename:  # Ignorer les "dossiers"
                                files.append(filename)
                return files
            else:
                s3_path = f"{self.bucket_name}/{s3_prefix}"
                files = [f.split('/')[-1] for f in self.fs.glob(f"{s3_path}**")]
                return files
        
        except Exception as e:
            logger.error(f"Erreur listing S3 {s3_prefix}: {e}")
            return []


def get_s3_loader_from_env() -> Optional[S3DocumentLoader]:
    """
    Crée un S3DocumentLoader depuis les variables d'environnement
    
    Variables attendues:
        - AWS_S3_BUCKET (requis)
        - AWS_S3_PREFIX (optionnel)
        - AWS_ACCESS_KEY_ID (optionnel, depuis credentials AWS)
        - AWS_SECRET_ACCESS_KEY (optionnel, depuis credentials AWS)
        - AWS_REGION (optionnel, défaut: eu-west-1)
        - AWS_S3_ENDPOINT_URL (optionnel, pour MinIO, etc.)
    
    Returns:
        S3DocumentLoader ou None si les variables ne sont pas configurées
    """
    bucket_name = os.getenv('AWS_S3_BUCKET')
    if not bucket_name:
        logger.info("AWS_S3_BUCKET non défini, utilisation du système de fichiers local")
        return None
    
    prefix = os.getenv('AWS_S3_PREFIX', '')
    region = os.getenv('AWS_REGION', 'eu-west-1')
    endpoint_url = os.getenv('AWS_S3_ENDPOINT_URL')
    
    try:
        loader = S3DocumentLoader(
            bucket_name=bucket_name,
            s3_prefix=prefix,
            aws_region=region,
            endpoint_url=endpoint_url
        )
        logger.info(f"✅ S3 loader initialisé : bucket={bucket_name}, prefix={prefix}")
        return loader
    except Exception as e:
        logger.error(f"❌ Erreur initialisation S3: {e}")
        return None

