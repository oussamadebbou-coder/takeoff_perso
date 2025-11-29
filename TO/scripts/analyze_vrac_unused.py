#!/usr/bin/env python3
"""
Script pour analyser le dossier vrac et identifier les fichiers non utilisés
(excluant les résultats et logs)
"""

import os
from pathlib import Path
import re

PROJECT_ROOT = Path(__file__).parent.parent
VRAC_DIR = PROJECT_ROOT / "vrac"

# Patterns pour exclure (résultats et logs)
EXCLUDE_PATTERNS = [
    r'.*\.log$',
    r'.*results.*',
    r'.*campaign_summary\.json$',
    r'.*detailed_results\.jsonl$',
    r'.*red_flags.*',
    r'.*gemini_pro_2_5/.*',  # Résultats gemini_pro_2_5
    r'.*claude_sonnet_4_5/.*',  # Résultats claude
    r'.*gemini_flash.*/.*',  # Résultats flash
]

# Fichiers/dossiers à garder (même s'ils ne sont pas référencés)
KEEP_PATTERNS = [
    r'.*\.pdf$',  # Garder les PDFs
    r'.*training_data.*',  # Garder les données d'entraînement
]

def should_exclude(file_path: Path) -> bool:
    """Vérifie si un fichier doit être exclu de l'analyse."""
    rel_path = str(file_path.relative_to(VRAC_DIR))
    
    # Vérifier les patterns d'exclusion
    for pattern in EXCLUDE_PATTERNS:
        if re.match(pattern, rel_path, re.IGNORECASE):
            return True
    
    return False

def should_keep(file_path: Path) -> bool:
    """Vérifie si un fichier doit être gardé même s'il n'est pas référencé."""
    rel_path = str(file_path.relative_to(VRAC_DIR))
    
    # Vérifier les patterns de conservation
    for pattern in KEEP_PATTERNS:
        if re.match(pattern, rel_path, re.IGNORECASE):
            return True
    
    return False

def search_in_codebase(file_name: str) -> bool:
    """Recherche si un fichier est référencé dans le codebase."""
    # Rechercher dans le code source
    for root, dirs, files in os.walk(PROJECT_ROOT):
        # Ignorer vrac, venv, __pycache__, .git
        if any(skip in root for skip in ['vrac', 'venv', '__pycache__', '.git', 'results']):
            continue
        
        for file in files:
            if file.endswith(('.py', '.yaml', '.yml', '.md', '.sh', '.txt')):
                file_path = Path(root) / file
                try:
                    with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                        content = f.read()
                        if file_name in content:
                            return True
                except:
                    pass
    
    return False

def analyze_vrac():
    """Analyse le dossier vrac et identifie les fichiers non utilisés."""
    print("="*80)
    print("🔍 ANALYSE DU DOSSIER VRAC")
    print("="*80)
    print(f"Dossier vrac: {VRAC_DIR}")
    print()
    
    files_to_delete = []
    files_to_keep = []
    excluded_files = []
    
    # Parcourir tous les fichiers dans vrac
    for root, dirs, files in os.walk(VRAC_DIR):
        for file in files:
            file_path = Path(root) / file
            
            # Vérifier si le fichier doit être exclu (résultats/logs)
            if should_exclude(file_path):
                excluded_files.append(file_path)
                continue
            
            # Vérifier si le fichier doit être gardé
            if should_keep(file_path):
                files_to_keep.append(file_path)
                continue
            
            # Vérifier si le fichier est référencé dans le codebase
            file_name = file_path.name
            rel_path = file_path.relative_to(VRAC_DIR)
            
            is_referenced = search_in_codebase(file_name) or search_in_codebase(str(rel_path))
            
            if not is_referenced:
                files_to_delete.append(file_path)
            else:
                files_to_keep.append(file_path)
    
    # Afficher les résultats
    print(f"📊 Statistiques:")
    print(f"  - Fichiers analysés: {len(files_to_delete) + len(files_to_keep) + len(excluded_files)}")
    print(f"  - Fichiers à supprimer: {len(files_to_delete)}")
    print(f"  - Fichiers à garder (référencés): {len(files_to_keep)}")
    print(f"  - Fichiers exclus (résultats/logs): {len(excluded_files)}")
    print()
    
    # Afficher les fichiers à supprimer par catégorie
    print("="*80)
    print("🗑️  FICHIERS À SUPPRIMER (non référencés)")
    print("="*80)
    
    # Grouper par type
    scripts = [f for f in files_to_delete if f.suffix == '.py']
    markdown = [f for f in files_to_delete if f.suffix == '.md']
    configs = [f for f in files_to_delete if f.suffix in ['.yaml', '.yml', '.json']]
    shell = [f for f in files_to_delete if f.suffix == '.sh']
    other = [f for f in files_to_delete if f.suffix not in ['.py', '.md', '.yaml', '.yml', '.json', '.sh']]
    
    if scripts:
        print(f"\n📜 Scripts Python ({len(scripts)} fichiers):")
        for f in sorted(scripts)[:50]:  # Limiter à 50 pour l'affichage
            print(f"   {f.relative_to(VRAC_DIR)}")
        if len(scripts) > 50:
            print(f"   ... et {len(scripts) - 50} autres scripts")
    
    if markdown:
        print(f"\n📄 Documents Markdown ({len(markdown)} fichiers):")
        for f in sorted(markdown):
            print(f"   {f.relative_to(VRAC_DIR)}")
    
    if configs:
        print(f"\n⚙️  Fichiers de configuration ({len(configs)} fichiers):")
        for f in sorted(configs):
            print(f"   {f.relative_to(VRAC_DIR)}")
    
    if shell:
        print(f"\n🐚 Scripts Shell ({len(shell)} fichiers):")
        for f in sorted(shell):
            print(f"   {f.relative_to(VRAC_DIR)}")
    
    if other:
        print(f"\n📦 Autres fichiers ({len(other)} fichiers):")
        for f in sorted(other)[:20]:
            print(f"   {f.relative_to(VRAC_DIR)}")
        if len(other) > 20:
            print(f"   ... et {len(other) - 20} autres fichiers")
    
    # Sauvegarder la liste dans un fichier
    output_file = PROJECT_ROOT / "vrac_files_to_delete.txt"
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write("# Liste des fichiers à supprimer du dossier vrac\n")
        f.write(f"# Total: {len(files_to_delete)} fichiers\n\n")
        for file_path in sorted(files_to_delete):
            f.write(f"{file_path.relative_to(VRAC_DIR)}\n")
    
    print()
    print("="*80)
    print(f"✅ Liste sauvegardée dans: {output_file}")
    print(f"📝 Total: {len(files_to_delete)} fichiers à supprimer")
    print("="*80)
    
    return files_to_delete

if __name__ == "__main__":
    analyze_vrac()

