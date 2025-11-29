"""
Script de filtrage et formatage des CSV pour l'évaluation.

Ce script :
1. Retire les lignes non conformes
2. Crée des colonnes séparées pour les documents multiples
3. Ne garde que les colonnes nécessaires pour l'évaluation
4. Applique les corrections identifiées (na_values, etc.)
"""

import pandas as pd
import re
from pathlib import Path
from typing import Dict, List, Tuple


# Mapping des colonnes CSV vers les champs Pydantic
COLUMN_MAPPINGS = {
    'beko': {
        # Informations personnelles
        'Civilité': 'civilite',
        'Prénom': 'prenom',
        'Nom': 'nom',
        'Téléphone': 'telephone',
        'Email': 'email',
        # Adresse
        'Adresse': 'adresse',
        'Complément adresse': 'complement_adresse',
        'Code postal': 'code_postal',
        'Ville': 'ville',
        'Pays': 'pays',
        # Point de vente
        'Enseigne': 'enseigne',
        'Code postal Point de vente': 'code_postal_pdv',
        'Ville Point de vente': 'ville_pdv',
        # Facture
        "Date d'achat": 'date_achat',
        'Montant total de la facture': 'montant_total',
        'Numero de facture ou ticket de caisse': 'numero_facture',
        # Produits
        'Références': 'references',
        'Gencode': 'gencode',
        'Numero de série': 'numero_serie',
    },
    'weber': {
        # Informations personnelles
        'Prénom': 'prenom',
        'Nom': 'nom',
        'Email': 'email',
        # Adresse
        'Adresse': 'adresse',
        'Complément adresse': 'complement_adresse',
        'Ville': 'ville',
        'Pays': 'pays',
        # Point de vente
        'Enseigne': 'enseigne',
        # Produits
        'Références': 'references',
        'Gencode': 'gencode',
        'Numero de série': 'numero_serie',
        # Facture
        "Date d'achat": 'date_achat',
        'Numero de facture ou ticket de caisse': 'numero_facture',
    },
    'speedy': {
        # Informations personnelles
        'Civilité': 'civilite',
        'Prénom': 'prenom',
        'Nom': 'nom',
        'Email': 'email',
        'Téléphone': 'telephone',
        'Date / année de naissance': 'date_naissance',
        # Adresse
        'Adresse': 'adresse',
        'Complément adresse': 'complement_adresse',
        'Code postal': 'code_postal',
        'Ville': 'ville',
        'Pays': 'pays',
        # Point de vente
        'Enseigne': 'enseigne',
        'Point de vente': 'point_vente',
        'Code postal Point de vente': 'code_postal_pdv',
        'Ville Point de vente': 'ville_pdv',
        # Produits
        'Références': 'references',
        'Gencode': 'gencode',
        'Nombre de références': 'nombre_references',
        'Numero de série': 'numero_serie',
        'Profil des pneumatiques': 'profil_pneumatiques',
        # Facture
        'Numero de facture ou ticket de caisse': 'numero_facture',
        "Date d'achat": 'date_achat',
    },
    'vileda': {
        # Informations personnelles
        'Civilité': 'civilite',
        'Prénom': 'prenom',
        'Nom': 'nom',
        'Email': 'email',
        # Adresse
        'Adresse': 'adresse',
        'Complément adresse': 'complement_adresse',
        'Code postal': 'code_postal',
        'Ville': 'ville',
        'Pays': 'pays',
        # Point de vente
        'Enseigne': 'enseigne',
        'Code postal Point de vente': 'code_postal_pdv',
        # Produits
        'Références': 'references',
        'Gencode': 'gencode',
        'Nombre de références': 'nombre_references',
        # Facture
        'Numero de facture ou ticket de caisse': 'numero_facture',
        "Date d'achat": 'date_achat',
        'Detail des prix': 'detail_prix',
    },
    'nathan': {
        # Informations personnelles
        'Civilité': 'civilite',
        'Prénom': 'prenom',
        'Nom': 'nom',
        'Email': 'email',
        'Date / année de naissance': 'date_naissance',
        # Adresse
        'Adresse': 'adresse',
        'Complément adresse': 'complement_adresse',
        'Code postal': 'code_postal',
        'Ville': 'ville',
        'Pays': 'pays',
        # Point de vente
        'Enseigne': 'enseigne',
        # Produits
        'Références': 'references',
        'Gencode': 'gencode',
        'Nombre de références': 'nombre_references',
        'Numero de série': 'numero_serie',
        # Facture
        "Date d'achat": 'date_achat',
        'Numero de facture ou ticket de caisse': 'numero_facture',
        'Detail des prix': 'detail_prix',
    }
}


def parse_documents_column(documents_str: str) -> Dict[str, List[str]]:
    """
    Parse la colonne Documents pour extraire les noms de fichiers par type.
    
    Format attendu: "Type1 : file1.jpg, Type2 : file2.pdf, Type2 : file3.png"
    
    Returns:
        Dict avec types de documents comme clés et listes de fichiers comme valeurs
    """
    if pd.isna(documents_str) or not isinstance(documents_str, str):
        return {}
    
    docs = {}
    
    # Découper par les types de documents (pattern: "texte : fichier")
    # Utiliser une regex pour capturer type:fichier
    pattern = r'([^:,]+)\s*:\s*([^,]+)'
    matches = re.findall(pattern, documents_str)
    
    for doc_type, filename in matches:
        doc_type = doc_type.strip()
        filename = filename.strip()
        
        if doc_type not in docs:
            docs[doc_type] = []
        docs[doc_type].append(filename)
    
    return docs


def create_document_columns(df: pd.DataFrame) -> pd.DataFrame:
    """
    Crée des colonnes séparées pour chaque document à partir de la colonne Documents.
    
    Par exemple, si on a 3 codes-barres, on crée:
    - "Le code-barres original découpé sur l'emballage du produit acheté"
    - "Le code-barres original découpé sur l'emballage du produit acheté_2"
    - "Le code-barres original découpé sur l'emballage du produit acheté_3"
    """
    if 'Documents' not in df.columns:
        print("⚠️  Colonne 'Documents' non trouvée")
        return df
    
    # Collecter tous les types de documents
    all_doc_types = {}
    for docs_str in df['Documents']:
        docs = parse_documents_column(docs_str)
        for doc_type, files in docs.items():
            if doc_type not in all_doc_types:
                all_doc_types[doc_type] = 0
            all_doc_types[doc_type] = max(all_doc_types[doc_type], len(files))
    
    print(f"  Types de documents détectés: {list(all_doc_types.keys())}")
    print(f"  Nombre max par type: {all_doc_types}")
    
    # Créer les colonnes
    for doc_type, max_count in all_doc_types.items():
        # Créer la première colonne (sans suffixe)
        df[doc_type] = None
        
        # Créer les colonnes supplémentaires (_2, _3, etc.)
        for i in range(2, max_count + 1):
            df[f"{doc_type}_{i}"] = None
    
    # Remplir les colonnes
    for idx, docs_str in enumerate(df['Documents']):
        docs = parse_documents_column(docs_str)
        for doc_type, files in docs.items():
            for i, filename in enumerate(files, 1):
                if i == 1:
                    df.at[idx, doc_type] = filename
                else:
                    df.at[idx, f"{doc_type}_{i}"] = filename
    
    return df


def filter_and_format_csv(
    input_path: str,
    output_path: str,
    campaign_id: str
) -> Tuple[int, int]:
    """
    Filtre et formate un CSV pour l'évaluation.
    
    Args:
        input_path: Chemin du CSV d'entrée
        output_path: Chemin du CSV de sortie
        campaign_id: ID de la campagne (beko, weber, speedy, vileda, nathan)
        
    Returns:
        Tuple (nombre_lignes_avant, nombre_lignes_après)
    """
    print(f"\n{'='*80}")
    print(f"Traitement: {campaign_id.upper()}")
    print(f"{'='*80}")
    
    # Charger le CSV avec traitement correct des valeurs NULL
    df = pd.read_csv(
        input_path,
        na_values=['\\N', 'NULL', '', 'nan', 'NaN', 'N/A', 'n/a']
    )
    
    lignes_avant = len(df)
    print(f"Lignes avant filtrage: {lignes_avant}")
    
    # 1. Créer les colonnes de documents AVANT de filtrer
    print(f"\nCréation des colonnes de documents...")
    df = create_document_columns(df)
    
    # 2. Filtrer les lignes non conformes APRÈS avoir créé les colonnes
    if 'Conforme / Non conforme' in df.columns:
        conformes_avant = (df['Conforme / Non conforme'] == 'Conforme').sum()
        df = df[df['Conforme / Non conforme'] == 'Conforme'].copy()
        # IMPORTANT: Reset l'index après filtrage pour éviter les décalages
        df = df.reset_index(drop=True)
        print(f"  ✅ Conformes gardés: {len(df)} / {lignes_avant}")
        print(f"  ❌ Non conformes retirés: {lignes_avant - len(df)}")
    else:
        print("  ⚠️  Colonne de conformité non trouvée, pas de filtrage")
    
    # 3. Mapper et garder uniquement les colonnes nécessaires
    print(f"\nMapping des colonnes...")
    mapping = COLUMN_MAPPINGS.get(campaign_id, {})
    
    # Créer le nouveau DataFrame avec les colonnes mappées
    new_df = pd.DataFrame()
    
    # Garder l'index
    new_df['Unnamed: 0'] = df.index
    
    # Mapper les colonnes de données
    for csv_col, pydantic_field in mapping.items():
        if csv_col in df.columns:
            new_df[csv_col] = df[csv_col]
            print(f"  ✅ {csv_col} → gardé")
        else:
            print(f"  ⚠️  {csv_col} → NON TROUVÉ dans le CSV")
    
    # Ajouter les colonnes de documents (garder les noms originaux)
    doc_columns = [col for col in df.columns if any(
        doc_type in col for doc_type in [
            "Facture d'achat",
            "ticket de caisse",
            "code-barres",
            "Numéro de série",
            "Photo",
            "Carte grise",
            "Bon de commande"
        ]
    )]
    
    for col in doc_columns:
        new_df[col] = df[col]
        print(f"  📄 {col} → gardé (document)")
    
    lignes_apres = len(new_df)
    
    # 4. Sauvegarder
    new_df.to_csv(output_path, index=False)
    print(f"\n✅ Sauvegardé: {output_path}")
    print(f"Lignes après: {lignes_apres}")
    print(f"Colonnes gardées: {len(new_df.columns)}")
    
    return lignes_avant, lignes_apres


def main():
    """Traiter tous les CSV"""
    print("="*80)
    print("FILTRAGE ET FORMATAGE DES CSV POUR ÉVALUATION")
    print("="*80)
    
    campaigns = ['beko', 'weber', 'speedy', 'vileda', 'nathan']
    
    input_dir = Path('/Users/sarah.harouni/Desktop/Labia/takeoff/new_process/data/csv_originaux')
    output_dir = Path('/Users/sarah.harouni/Desktop/Labia/takeoff/new_process/data/csv_filtres')
    
    stats = {}
    
    for campaign in campaigns:
        input_path = input_dir / f'df_{campaign}.csv'
        output_path = output_dir / f'df_{campaign}_evaluation_filtered_v3.csv'
        
        if not input_path.exists():
            print(f"\n⚠️  Fichier non trouvé: {input_path}")
            continue
        
        avant, apres = filter_and_format_csv(
            str(input_path),
            str(output_path),
            campaign
        )
        
        stats[campaign] = {
            'avant': avant,
            'apres': apres,
            'taux_conforme': (apres / avant * 100) if avant > 0 else 0
        }
    
    # Résumé final
    print(f"\n{'='*80}")
    print("RÉSUMÉ FINAL")
    print(f"{'='*80}\n")
    
    print(f"{'Campagne':<15} {'Avant':<10} {'Après':<10} {'% Conformes'}")
    print("-" * 50)
    for campaign, stat in stats.items():
        print(f"{campaign:<15} {stat['avant']:<10} {stat['apres']:<10} {stat['taux_conforme']:.1f}%")
    
    print(f"\n✅ Traitement terminé !")
    print(f"Fichiers générés dans: {output_dir}")


if __name__ == '__main__':
    main()