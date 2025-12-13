#!/bin/bash
# Script pour nettoyer le cache Python sur Onyxia
# Usage: bash scripts/clean_python_cache.sh

echo "🧹 Nettoyage du cache Python..."

# Trouver et supprimer tous les dossiers __pycache__
find . -type d -name "__pycache__" -exec rm -r {} + 2>/dev/null || true

# Trouver et supprimer tous les fichiers .pyc
find . -type f -name "*.pyc" -delete 2>/dev/null || true

# Trouver et supprimer tous les fichiers .pyo
find . -type f -name "*.pyo" -delete 2>/dev/null || true

# Trouver et supprimer tous les fichiers .pyd (Windows)
find . -type f -name "*.pyd" -delete 2>/dev/null || true

echo "✅ Cache Python nettoyé !"
echo ""
echo "💡 Pour forcer le rechargement des modules Python, vous pouvez aussi :"
echo "   1. Redémarrer votre service Python/interpréteur"
echo "   2. Utiliser: python -B votre_script.py (désactive le cache)"
echo "   3. Utiliser: PYTHONDONTWRITEBYTECODE=1 python votre_script.py"

