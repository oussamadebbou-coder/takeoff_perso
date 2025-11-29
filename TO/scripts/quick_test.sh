#!/bin/bash
# Test rapide sur 10 documents
# Usage: ./scripts/quick_test.sh <campaign> <model>

set -e

CAMPAIGN=${1:-beko}
MODEL=${2:-gemini_flash_2_5}

echo "🧪 TEST RAPIDE"
echo "  Campagne: $CAMPAIGN"
echo "  Modèle: $MODEL"
echo "  Documents: 10 (test)"
echo ""

python src/evaluation/run_evaluation.py \
    --campaign "$CAMPAIGN" \
    --model "$MODEL" \
    --max-documents 10

echo ""
echo "✓ Test terminé - vérifiez les résultats"