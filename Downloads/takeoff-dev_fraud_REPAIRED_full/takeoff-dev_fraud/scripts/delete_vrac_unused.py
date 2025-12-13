#!/usr/bin/env python3
"""
Script pour supprimer les fichiers non utilisés du dossier vrac
"""

import os
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).parent.parent
VRAC_DIR = PROJECT_ROOT / "vrac"
LIST_FILE = PROJECT_ROOT / "vrac_files_to_delete.txt"

def delete_files():
    """Supprime les fichiers listés dans vrac_files_to_delete.txt"""
    
    if not LIST_FILE.exists():
        print(f"❌ Fichier de liste introuvable: {LIST_FILE}")
        return False
    
    print("="*80)
    print("🗑️  SUPPRESSION DES FICHIERS NON UTILISÉS DU DOSSIER VRAC")
    print("="*80)
    print(f"Dossier vrac: {VRAC_DIR}")
    print(f"Liste des fichiers: {LIST_FILE}")
    print()
    
    # Lire la liste des fichiers à supprimer
    files_to_delete = []
    with open(LIST_FILE, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#'):
                file_path = VRAC_DIR / line
                if file_path.exists():
                    files_to_delete.append(file_path)
    
    if not files_to_delete:
        print("✅ Aucun fichier à supprimer")
        return True
    
    print(f"📋 {len(files_to_delete)} fichiers à supprimer")
    print()
    
    # Supprimer les fichiers
    deleted = 0
    errors = 0
    
    for file_path in files_to_delete:
        try:
            file_path.unlink()
            deleted += 1
            if deleted % 50 == 0:
                print(f"   ✅ {deleted} fichiers supprimés...")
        except Exception as e:
            print(f"   ❌ Erreur lors de la suppression de {file_path.relative_to(VRAC_DIR)}: {e}")
            errors += 1
    
    print()
    print("="*80)
    print(f"✅ Suppression terminée:")
    print(f"   - Fichiers supprimés: {deleted}")
    print(f"   - Erreurs: {errors}")
    print("="*80)
    
    # Supprimer les dossiers vides
    print()
    print("🧹 Nettoyage des dossiers vides...")
    empty_dirs = 0
    for root, dirs, files in os.walk(VRAC_DIR, topdown=False):
        try:
            dir_path = Path(root)
            # Ne pas supprimer le dossier vrac lui-même
            if dir_path != VRAC_DIR:
                # Vérifier si le dossier est vide
                if not any(dir_path.iterdir()):
                    dir_path.rmdir()
                    empty_dirs += 1
        except Exception as e:
            pass  # Ignorer les erreurs (dossiers non vides, permissions, etc.)
    
    print(f"   ✅ {empty_dirs} dossiers vides supprimés")
    
    return True

if __name__ == "__main__":
    if "--confirm" not in sys.argv:
        print("⚠️  Mode DRY RUN - Aucun fichier ne sera supprimé")
        print("   Utilisez --confirm pour supprimer réellement les fichiers")
        sys.exit(0)
    
    delete_files()

