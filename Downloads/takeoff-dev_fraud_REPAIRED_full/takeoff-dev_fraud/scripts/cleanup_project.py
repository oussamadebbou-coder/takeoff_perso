#!/usr/bin/env python3
"""
Script pour nettoyer le projet et déplacer dans vrac tout ce qui n'est pas
nécessaire pour utiliser ou évaluer le modèle gemini_pro_2_5.
"""

import shutil
from pathlib import Path
from typing import List, Tuple

PROJECT_ROOT = Path(__file__).parent.parent
VRAC_DIR = PROJECT_ROOT / "vrac"

# Fichiers/dossiers essentiels pour gemini_pro_2_5
ESSENTIAL_FILES = {
    # Code source essentiel
    "src/models/gemini_pro_2_5.py",
    "src/models/base_extractor.py",
    "src/models/extractor_utils.py",
    "src/evaluation/run_evaluation_multi_documents.py",
    "src/evaluation/campaign_evaluator.py",
    "src/evaluation/load_documents_by_column.py",
    "src/common/",
    # Configurations
    "config/models_config.yaml",
    "config/evaluation_config.yaml",
    # Scripts essentiels
    "scripts/evaluation/generate_report_max40.py",
    "scripts/evaluation/generate_html_from_markdown.py",
    "scripts/evaluation/run_gemini_pro_2_5_onyxia.py",
    # Données
    "data/validated_documents_for_upload/",
    "new_process/data/csv_filtres/",
    # Documentation essentielle
    "docs/ERREURS_DONNEES_CSV_AVEC_CORRECTIONS.md",
    "docs/ERREURS_DONNEES_CSV_AVEC_CORRECTIONS.html",
    "README.md",
    "requirements.txt",
}

# Patterns de fichiers à déplacer
PATTERNS_TO_MOVE = {
    # Autres modèles
    "src/models/gemini_flash_2_0.py",
    "src/models/gemini_flash_2_5.py",
    "src/models/claude_sonnet_4_5.py",
    "src/models/*_dspy.py",
    # Scripts d'analyse/recalcul/reorganisation
    "scripts/analyze_*.py",
    "scripts/recalculate_*.py",
    "scripts/reorganize_*.py",
    "scripts/remove_duplicate_*.py",
    "scripts/remove_duplicates_from_markdown.py",
    "scripts/compare_*.py",
    "scripts/extract_*.py",
    "scripts/identify_*.py",
    "scripts/load_*.py",
    "scripts/optimize_*.py",
    "scripts/prepare_*.py",
    "scripts/prefilter_*.py",
    "scripts/relancer_*.py",
    "scripts/select_*.py",
    "scripts/split_*.py",
    "scripts/test_*.py",
    "scripts/run_all_*.py",
    "scripts/run_evaluation_*.py",
    "scripts/run_evaluations_onyxia_*.py",
    "scripts/run_evaluation_simple.py",
    "scripts/display_*.py",
    "scripts/evaluate_*.py",
    "scripts/check_*.py",
    "scripts/apply_*.py",
    "scripts/quick_test.sh",
    # Documents markdown d'analyse (sauf rapport final)
    "docs/ANALYSE_*.md",
    "docs/CAS_*.md",
    "docs/COMMANDES_*.md",
    "docs/CORRECTION_*.md",
    "docs/EVALUATIONS_*.md",
    "docs/EXEMPLES_*.md",
    "docs/FICHIERS_*.md",
    "docs/GUIDE_*.md",
    "docs/LOGS_*.md",
    "docs/PERFORMANCES_*.md",
    "docs/PROMPTS_*.md",
    "docs/RECAPITULATIF_*.md",
    "docs/REFLEXION_*.md",
    "docs/TOPO_*.md",
    "docs/VOIR_*.md",
    "docs/APPROCHE_*.md",
    "docs/ERREURS_DONNEES_CSV.md",
    "docs/ERREURS_TOUS_TYPES_DOCUMENTS.md",
    "docs/ERREURS_DONNEES_CSV_AVEC_CORRECTIONS_BACKUP*.md",
    "docs/ERREURS_DONNEES_CSV_AVEC_CORRECTIONS_REORGANIZED.md",
    # Anciens résultats
    "results/gemini_flash_2_0/",
    "results/gemini_flash_2_5/",
    "results/claude_sonnet_4_5/",
    "results/*_dspy/",
    # Logs anciens (garder seulement les récents)
    "logs/gemini_flash_*.log",
    "logs/claude_*.log",
    "logs/*_dspy_*.log",
    # Configurations DSPy
    "config/dspy/",
    # Données d'entraînement DSPy
    "data/dspy_training/",
    "src/dspy_training/",
    # Anciens résultats et backups
    "data/rapport_final/",
    "data/results_serie_5/",
    "rapport_final/",
    # PDFs
    "Rapport d'Évaluation - Analyses Multi-Modèles*.pdf",
    # Fichiers de test
    "test_worst_examples.json",
    "analyse_problemes_donnees_UPDATED.md",
    "specifications_champs_campagnes.md",
    # Scripts markdown
    "scripts/GUIDE_*.md",
    "scripts/SCRIPTS_ESSENTIELS.md",
    # Dossier vraic (déjà dans vrac)
    "scripts/vraic/",
}


def should_keep_file(file_path: Path) -> bool:
    """Vérifie si un fichier doit être conservé."""
    rel_path = file_path.relative_to(PROJECT_ROOT)
    rel_str = str(rel_path)
    
    # Vérifier les fichiers essentiels exacts
    if rel_str in ESSENTIAL_FILES:
        return True
    
    # Vérifier les dossiers essentiels
    for essential in ESSENTIAL_FILES:
        if essential.endswith("/") and rel_str.startswith(essential):
            return True
    
    # Vérifier les patterns à déplacer
    for pattern in PATTERNS_TO_MOVE:
        if pattern.endswith("/"):
            if rel_str.startswith(pattern):
                return False
        elif "*" in pattern:
            import fnmatch
            if fnmatch.fnmatch(rel_str, pattern):
                return False
        else:
            if rel_str == pattern:
                return False
    
    # Par défaut, garder les fichiers qui ne matchent pas les patterns
    return True


def move_to_vrac(file_path: Path, dry_run: bool = False) -> Tuple[bool, str]:
    """Déplace un fichier/dossier dans vrac."""
    if not file_path.exists():
        return False, f"Fichier introuvable: {file_path}"
    
    rel_path = file_path.relative_to(PROJECT_ROOT)
    dest_path = VRAC_DIR / rel_path
    
    if dry_run:
        return True, f"DRY RUN: {file_path} -> {dest_path}"
    
    try:
        # Créer le dossier parent dans vrac si nécessaire
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Déplacer le fichier/dossier
        shutil.move(str(file_path), str(dest_path))
        return True, f"✅ Déplacé: {rel_path}"
    except Exception as e:
        return False, f"❌ Erreur: {rel_path} - {str(e)}"


def cleanup_project(dry_run: bool = True):
    """Nettoie le projet en déplaçant les fichiers non essentiels."""
    print("="*80)
    print("🧹 NETTOYAGE DU PROJET")
    print("="*80)
    print(f"Mode: {'DRY RUN (simulation)' if dry_run else 'EXÉCUTION RÉELLE'}")
    print(f"Dossier vrac: {VRAC_DIR}")
    print()
    
    # Créer le dossier vrac
    if not dry_run:
        VRAC_DIR.mkdir(exist_ok=True)
    
    files_to_move = []
    
    # Parcourir les fichiers/dossiers à vérifier
    print("📋 Analyse des fichiers...")
    
    # Vérifier les modèles
    models_dir = PROJECT_ROOT / "src/models"
    if models_dir.exists():
        for model_file in models_dir.glob("*.py"):
            if not should_keep_file(model_file):
                files_to_move.append(model_file)
    
    # Vérifier les scripts
    scripts_dir = PROJECT_ROOT / "scripts"
    if scripts_dir.exists():
        for script_file in scripts_dir.rglob("*"):
            if script_file.is_file() and not should_keep_file(script_file):
                files_to_move.append(script_file)
    
    # Vérifier les documents
    docs_dir = PROJECT_ROOT / "docs"
    if docs_dir.exists():
        for doc_file in docs_dir.glob("*.md"):
            if not should_keep_file(doc_file):
                files_to_move.append(doc_file)
        for doc_file in docs_dir.glob("*.html"):
            if not should_keep_file(doc_file):
                files_to_move.append(doc_file)
    
    # Vérifier les résultats
    results_dir = PROJECT_ROOT / "results"
    if results_dir.exists():
        for result_dir in results_dir.iterdir():
            if result_dir.is_dir() and not should_keep_file(result_dir):
                files_to_move.append(result_dir)
    
    # Vérifier les logs
    logs_dir = PROJECT_ROOT / "logs"
    if logs_dir.exists():
        for log_file in logs_dir.glob("*.log"):
            if not should_keep_file(log_file):
                files_to_move.append(log_file)
    
    # Vérifier les configurations
    config_dir = PROJECT_ROOT / "config"
    if config_dir.exists():
        for config_item in config_dir.rglob("*"):
            if config_item.exists() and not should_keep_file(config_item):
                files_to_move.append(config_item)
    
    # Vérifier les fichiers à la racine
    for root_file in PROJECT_ROOT.iterdir():
        if root_file.is_file() and not should_keep_file(root_file):
            files_to_move.append(root_file)
    
    # Afficher les fichiers à déplacer
    print(f"\n📦 {len(files_to_move)} fichiers/dossiers à déplacer:\n")
    
    for file_path in sorted(files_to_move):
        success, message = move_to_vrac(file_path, dry_run=dry_run)
        print(f"  {message}")
    
    print(f"\n{'='*80}")
    print(f"✅ Analyse terminée: {len(files_to_move)} fichiers identifiés")
    if dry_run:
        print("⚠️  Mode DRY RUN - Aucun fichier n'a été déplacé")
        print("   Relancez avec --execute pour déplacer réellement les fichiers")
    print("="*80)


if __name__ == "__main__":
    import sys
    
    dry_run = "--execute" not in sys.argv
    
    if dry_run:
        print("⚠️  Mode DRY RUN activé par défaut")
        print("   Utilisez --execute pour déplacer réellement les fichiers\n")
    
    cleanup_project(dry_run=dry_run)

