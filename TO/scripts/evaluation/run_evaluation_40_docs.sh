#!/bin/bash
# Script pour lancer les évaluations sur les 5 campagnes avec 40 documents max
# Modèle: gemini_pro_2_5

cd "$(dirname "$0")/.." || exit 1

echo "🚀 Lancement des évaluations avec 40 documents max par campagne"
echo "📊 Modèle: gemini_pro_2_5"
echo "📁 Campagnes: beko, nathan, speedy, vileda, weber"
echo ""

python3 scripts/evaluation/run_gemini_pro_2_5_onyxia.py

echo ""
echo "✅ Évaluations lancées !"
echo "📋 Consultez les logs dans le dossier 'logs/' pour suivre la progression"

