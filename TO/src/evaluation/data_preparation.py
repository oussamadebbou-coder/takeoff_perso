"""
Script de préparation des données depuis le CSV Beko
Charge le CSV, filtre les factures/tickets, et prépare pour l'évaluation
"""

import pandas as pd
import os
import logging
from typing import List, Dict, Tuple
from pathlib import Path


logger = logging.getLogger(__name__)


def clean_csv_value(value):
    """
    Nettoie et convertit les valeurs du CSV en string.
    Gère les NaN, les types numériques, et normalise les formats.
    """
    if pd.isna(value) or value == '' or str(value).lower() == 'nan':
        return None
    
    # Convertir en string et nettoyer
    cleaned = str(value).strip()
    
    # Supprimer les ".0" inutiles pour les codes postaux
    if cleaned.endswith('.0') and cleaned[:-2].isdigit():
        cleaned = cleaned[:-2]
    
    return cleaned


def load_beko_csv(csv_path: str) -> pd.DataFrame:
    """Charge le CSV d'évaluation Beko"""
    logger.info(f"Chargement CSV: {csv_path}")
    
    try:
        df = pd.read_csv(csv_path)
        logger.info(f"✓ CSV chargé: {len(df)} lignes")
        return df
    except Exception as e:
        logger.error(f"✗ Erreur chargement CSV: {e}")
        raise


def extract_documents_info(df: pd.DataFrame, uploads_dir: str) -> Tuple[List[Dict], Dict]:
    """
    Extrait les informations des documents depuis le CSV
    Focus sur la colonne "Facture ou ticket de caisse"
    
    Returns:
        (documents_list, ground_truths_dict)
    """
    documents = []
    ground_truths = {}
    
    logger.info("Extraction des informations de documents...")
    
    for idx, row in df.iterrows():
        participation_id = str(row.get('numero_participation', f'part_{idx}'))
        
        # Colonne "Facture ou ticket de caisse"
        facture_ticket_files = row.get("Facture d'achat ou ticket de caisse", "")
        if pd.isna(facture_ticket_files) or facture_ticket_files == '':
            continue
        
        # Peut contenir plusieurs fichiers séparés (ex: "file1.jpg, file2.pdf")
        # Pour simplifier, on prend le premier fichier mentionné
        files = str(facture_ticket_files).split(',')
        
        for file_idx, file_str in enumerate(files):
            file_str = file_str.strip()
            
            if not file_str:
                continue
            
            # Construire le chemin vers le fichier
            file_path = os.path.join(uploads_dir, file_str)
            
            if not os.path.exists(file_path):
                logger.warning(f"Fichier introuvable: {file_path}")
                continue
            
            # Créer un document_id unique
            document_id = f"beko_{participation_id}_facture_{file_idx}"
            
            # Informations du document
            doc_info = {
                'document_id': document_id,
                'participation_id': participation_id,
                'campagne_id': 'beko',
                'type_document': 'facture_ticket',
                'file_path': file_path
            }
            
            documents.append(doc_info)
            
            # Vérité terrain (ground truth) depuis le CSV - 24 champs Beko
            # IMPORTANT: Utiliser clean_csv_value pour tous les champs
            ground_truth = {
                # Informations personnelles (7 champs)
                'civilite': clean_csv_value(row.get('Civilité')),
                'prenom': clean_csv_value(row.get('Prénom')),
                'nom': clean_csv_value(row.get('Nom')),
                'raison_sociale': clean_csv_value(row.get('Raison Sociale')),
                'telephone': clean_csv_value(row.get('Téléphone')),
                'email': clean_csv_value(row.get('Email')),
                'date_naissance': clean_csv_value(row.get('Date / année de naissance')),
                
                # Adresse client (5 champs)
                'adresse': clean_csv_value(row.get('Adresse')),
                'complement_adresse': clean_csv_value(row.get('Complément adresse')),
                'code_postal': clean_csv_value(row.get('Code postal')),
                'ville': clean_csv_value(row.get('Ville')),
                'pays': clean_csv_value(row.get('Pays')),
                
                # Informations bancaires (1 champ)
                'iban': clean_csv_value(row.get('Iban')),
                
                # Point de vente (4 champs)
                'enseigne': clean_csv_value(row.get('Enseigne')),
                'point_vente': clean_csv_value(row.get('Point de vente')),
                'code_postal_pdv': clean_csv_value(row.get('Code postal Point de vente')),
                'ville_pdv': clean_csv_value(row.get('Ville Point de vente')),
                
                # Informations facture (4 champs)
                'numero_facture': clean_csv_value(row.get("Facture d'achat ou ticket de caisse")),
                'date_achat': clean_csv_value(row.get('Date / année de naissance')),  # À adapter selon votre CSV
                'montant_total': clean_csv_value(row.get('Montant total de la facture')),
                'montant_eligible': clean_csv_value(row.get('Detail des prix')),
                
                # Informations produits (3 champs)
                'references': clean_csv_value(row.get('Références')),
                'gencode': clean_csv_value(row.get('Numero de série')),  # Adapter selon colonne
                'numero_serie': clean_csv_value(row.get('Numero de série'))
            }
            
            ground_truths[document_id] = ground_truth
    
    logger.info(f"✓ {len(documents)} documents extraits du CSV")
    return documents, ground_truths


def extract_references(row) -> List[str]:
    """Extrait les références produits depuis une ligne du CSV"""
    references = []
    
    # La colonne "references" peut contenir plusieurs références séparées
    refs_str = row.get('references', '')
    
    if pd.notna(refs_str) and refs_str != '':
        # Diviser par virgule, point-virgule, ou autre séparateur
        refs_list = str(refs_str).replace(';', ',').split(',')
        references = [r.strip() for r in refs_list if r.strip()]
    
    return references


def prepare_evaluation_data(
    csv_path: str,
    uploads_dir: str
) -> Tuple[List[Dict], Dict]:
    """
    Prépare toutes les données nécessaires pour l'évaluation
    
    Args:
        csv_path: Chemin vers le CSV Beko
        uploads_dir: Répertoire contenant les fichiers uploadés
    
    Returns:
        (documents_list, ground_truths_dict)
    """
    # Charger le CSV
    df = load_beko_csv(csv_path)
    
    # Extraire les documents et ground truths
    documents, ground_truths = extract_documents_info(df, uploads_dir)
    
    return documents, ground_truths


if __name__ == "__main__":
    # Test du chargement
    import argparse
    
    parser = argparse.ArgumentParser(description="Préparer les données Beko")
    parser.add_argument("--csv", required=True, help="Chemin vers le CSV")
    parser.add_argument("--uploads-dir", required=True, help="Répertoire des fichiers")
    
    args = parser.parse_args()
    
    logging.basicConfig(level=logging.INFO)
    
    documents, ground_truths = prepare_evaluation_data(args.csv, args.uploads_dir)
    
    print(f"\n{len(documents)} documents préparés")
    print(f"{len(ground_truths)} ground truths")
    
    if documents:
        print(f"\nExemple de document:")
        print(documents[0])
        print(f"\nGround truth correspondant:")
        print(ground_truths[documents[0]['document_id']])