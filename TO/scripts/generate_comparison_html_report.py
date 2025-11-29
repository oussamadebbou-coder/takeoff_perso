#!/usr/bin/env python3
"""
Script pour générer un rapport HTML de comparaison Baseline vs DSPy
Utilise les résultats corrigés et génère un rapport HTML avec mention "VERSION CORRIGÉE"
"""

import json
import base64
from pathlib import Path
from collections import defaultdict
from datetime import datetime
import sys

# Ajouter le chemin du projet
sys.path.insert(0, str(Path(__file__).parent.parent))

from scripts.extract_and_update_comparison import (
    find_baseline_results_max50,
    find_dspy_results_max50,
    extract_key_metrics,
    calculate_improvement
)

def encode_image_to_base64(image_path: Path) -> str:
    """Encode une image en base64 pour l'inclure directement dans le HTML"""
    if not image_path.exists():
        return ""
    
    try:
        suffix = image_path.suffix.lower()
        mime_types = {
            '.png': 'image/png',
            '.jpg': 'image/jpeg',
            '.jpeg': 'image/jpeg',
            '.gif': 'image/gif',
            '.svg': 'image/svg+xml',
            '.webp': 'image/webp'
        }
        mime_type = mime_types.get(suffix, 'image/png')
        
        with open(image_path, 'rb') as f:
            image_data = f.read()
            base64_data = base64.b64encode(image_data).decode('utf-8')
            return f"data:{mime_type};base64,{base64_data}"
    except Exception as e:
        return ""

def generate_comparison_html_report():
    """Génère le rapport HTML de comparaison Baseline vs DSPy"""
    
    print("=" * 80)
    print("GÉNÉRATION DU RAPPORT HTML DE COMPARAISON BASELINE VS DSPY")
    print("=" * 80)
    print()
    print("🔒 MODE LECTURE SEULE - Utilisation des résultats corrigés")
    print()
    
    # Charger les résultats
    baseline_results = find_baseline_results_max50()
    dspy_results = find_dspy_results_max50()
    
    print(f"📊 Résultats baseline trouvés: {len(baseline_results)}")
    print(f"📊 Résultats DSPy trouvés: {len(dspy_results)}")
    print()
    
    # Trouver les paires à comparer
    comparisons = []
    total_corrections = 0
    
    for key in baseline_results.keys():
        if key in dspy_results:
            baseline = extract_key_metrics(baseline_results[key]['data'])
            dspy = extract_key_metrics(dspy_results[key]['data'])
            
            if baseline and dspy:
                # Compter les corrections
                baseline_corrections = baseline_results[key]['data'].get('_total_corrections', 0)
                dspy_corrections = dspy_results[key]['data'].get('_total_corrections', 0)
                total_corrections += baseline_corrections + dspy_corrections
                
                comparisons.append({
                    'key': key,
                    'model': baseline['model'],
                    'campaign': baseline['campaign'],
                    'baseline': baseline,
                    'dspy': dspy,
                    'baseline_source': baseline_results[key]['source'],
                    'dspy_source': dspy_results[key]['source'],
                    'baseline_corrections': baseline_corrections,
                    'dspy_corrections': dspy_corrections
                })
    
    print(f"✅ Paires comparables trouvées: {len(comparisons)}")
    print(f"🔧 Total corrections appliquées: {total_corrections}")
    print()
    
    # Calculer les statistiques globales
    total_improvements = {
        'precision': [],
        'exploitabilite': [],
        'participations_validables': []
    }
    
    for comp in comparisons:
        baseline = comp['baseline']
        dspy = comp['dspy']
        
        prec_improvement = calculate_improvement(baseline['precision_globale'], dspy['precision_globale'])
        if prec_improvement is not None:
            total_improvements['precision'].append(prec_improvement)
        
        expl_improvement = calculate_improvement(baseline['taux_exploitabilite'], dspy['taux_exploitabilite'])
        if expl_improvement is not None:
            total_improvements['exploitabilite'].append(expl_improvement)
        
        valid_improvement = calculate_improvement(baseline['taux_participations_validables'], dspy['taux_participations_validables'])
        if valid_improvement is not None:
            total_improvements['participations_validables'].append(valid_improvement)
    
    # Générer le HTML
    timestamp = datetime.now().strftime('%d/%m/%Y à %H:%M')
    
    html = f'''<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Comparaison Baseline vs DSPy - VERSION CORRIGÉE</title>
    <style>
        * {{
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }}
        
        body {{
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            padding: 20px;
            color: #333;
        }}
        
        .container {{
            max-width: 1600px;
            margin: 0 auto;
            background: white;
            border-radius: 15px;
            box-shadow: 0 10px 40px rgba(0,0,0,0.2);
            overflow: hidden;
        }}
        
        .header {{
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 40px;
            text-align: center;
        }}
        
        .header h1 {{
            font-size: 2.5em;
            margin-bottom: 10px;
        }}
        
        .corrected-badge {{
            display: inline-block;
            background: #FFD700;
            color: #000;
            padding: 10px 20px;
            border-radius: 25px;
            font-weight: bold;
            font-size: 1.2em;
            margin: 20px 0;
            box-shadow: 0 4px 15px rgba(255, 215, 0, 0.4);
        }}
        
        .correction-info {{
            background: #FFF3CD;
            border: 2px solid #FFC107;
            border-radius: 10px;
            padding: 20px;
            margin: 20px 40px;
        }}
        
        .correction-info h3 {{
            color: #856404;
            margin-bottom: 10px;
        }}
        
        .stats-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
            gap: 20px;
            padding: 40px;
        }}
        
        .stat-card {{
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 25px;
            border-radius: 10px;
            text-align: center;
            box-shadow: 0 4px 15px rgba(0,0,0,0.1);
        }}
        
        .stat-card h3 {{
            font-size: 2.5em;
            margin-bottom: 10px;
        }}
        
        .stat-card p {{
            font-size: 1.1em;
            opacity: 0.9;
        }}
        
        .comparison-section {{
            margin: 40px;
            padding: 30px;
            background: #f8f9fa;
            border-radius: 10px;
        }}
        
        .comparison-table {{
            width: 100%;
            border-collapse: collapse;
            margin: 20px 0;
            background: white;
            border-radius: 10px;
            overflow: hidden;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
        }}
        
        .comparison-table th {{
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 15px;
            text-align: left;
            font-weight: 600;
        }}
        
        .comparison-table td {{
            padding: 12px 15px;
            border-bottom: 1px solid #eee;
        }}
        
        .comparison-table tr:hover {{
            background: #f5f5f5;
        }}
        
        .improvement-positive {{
            color: #28a745;
            font-weight: bold;
        }}
        
        .improvement-negative {{
            color: #dc3545;
            font-weight: bold;
        }}
        
        .improvement-neutral {{
            color: #6c757d;
        }}
        
        .source-badge {{
            display: inline-block;
            padding: 4px 8px;
            border-radius: 4px;
            font-size: 0.85em;
            font-weight: 600;
        }}
        
        .source-corrected {{
            background: #d4edda;
            color: #155724;
        }}
        
        .source-existing {{
            background: #d1ecf1;
            color: #0c5460;
        }}
        
        .source-log {{
            background: #fff3cd;
            color: #856404;
        }}
        
        .campaign-group {{
            margin-bottom: 40px;
        }}
        
        .campaign-header {{
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 15px 20px;
            border-radius: 10px 10px 0 0;
            font-size: 1.3em;
            font-weight: bold;
        }}
        
        .footer {{
            background: #f8f9fa;
            padding: 30px;
            text-align: center;
            color: #666;
            border-top: 2px solid #eee;
        }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>📊 Comparaison Baseline vs DSPy</h1>
            <div class="corrected-badge">✅ VERSION CORRIGÉE</div>
            <p style="margin-top: 20px; font-size: 1.1em;">
                Généré le {timestamp}
            </p>
        </div>
        
        <div class="correction-info">
            <h3>🔧 Informations sur les Corrections</h3>
            <p><strong>Total de corrections appliquées : {total_corrections}</strong></p>
            <p>Ce rapport utilise les résultats recalculés avec la validation correcte pour :</p>
            <ul style="margin-left: 20px; margin-top: 10px;">
                <li><strong>Champ numero_serie</strong> : Validation du format "numero_serie - référence" (extraction de la partie avant " - ")</li>
                <li><strong>Autres champs</strong> : Validation du format "valeur - référence" pour les champs comme references</li>
            </ul>
            <p style="margin-top: 15px; font-style: italic;">
                ⚠️ Les résultats originaux n'ont pas été modifiés. Cette version corrigée permet une évaluation plus précise des performances.
            </p>
        </div>
        
        <div class="stats-grid">
            <div class="stat-card">
                <h3>{len(comparisons)}</h3>
                <p>Comparaisons</p>
            </div>
            <div class="stat-card">
                <h3>{len(set(c['model'] for c in comparisons))}</h3>
                <p>Modèles Comparés</p>
            </div>
            <div class="stat-card">
                <h3>{len(set(c['campaign'] for c in comparisons))}</h3>
                <p>Campagnes Comparées</p>
            </div>
            <div class="stat-card">
                <h3>{sum(total_improvements['precision']) / len(total_improvements['precision']):+.2f}%</h3>
                <p>Amélioration Moyenne Précision</p>
            </div>
        </div>
'''
    
    # Grouper par campagne
    by_campaign = defaultdict(list)
    for comp in comparisons:
        by_campaign[comp['campaign']].append(comp)
    
    # Couleurs pour les campagnes
    campaign_colors = {
        'beko': '#FF6B6B',
        'nathan': '#4ECDC4',
        'speedy': '#45B7D1',
        'vileda': '#FFA07A',
        'weber': '#98D8C8'
    }
    
    # Générer les sections par campagne
    for campaign in sorted(by_campaign.keys()):
        comps = sorted(by_campaign[campaign], key=lambda x: x['model'])
        color = campaign_colors.get(campaign, '#667eea')
        
        html += f'''
        <div class="comparison-section">
            <div class="campaign-header" style="background: {color};">
                📋 Campagne {campaign.upper()}
            </div>
            <table class="comparison-table">
                <thead>
                    <tr>
                        <th>Modèle</th>
                        <th>Métrique</th>
                        <th>Baseline</th>
                        <th>DSPy</th>
                        <th>Amélioration</th>
                        <th>Source Baseline</th>
                        <th>Source DSPy</th>
                    </tr>
                </thead>
                <tbody>
'''
        
        for comp in comps:
            model = comp['model']
            baseline = comp['baseline']
            dspy = comp['dspy']
            
            # Précision globale
            prec_baseline = baseline['precision_globale']
            prec_dspy = dspy['precision_globale']
            prec_improvement = calculate_improvement(prec_baseline, prec_dspy)
            
            improvement_class = 'improvement-neutral'
            if prec_improvement is not None:
                if prec_improvement > 0:
                    improvement_class = 'improvement-positive'
                elif prec_improvement < 0:
                    improvement_class = 'improvement-negative'
            
            improvement_str = f"{prec_improvement:+.2f}%" if prec_improvement is not None else "N/A"
            
            baseline_source_class = 'source-corrected' if comp['baseline_source'] == 'corrected' else ('source-existing' if comp['baseline_source'] == 'existing' else 'source-log')
            dspy_source_class = 'source-corrected' if comp['dspy_source'] == 'corrected' else ('source-existing' if comp['dspy_source'] == 'existing' else 'source-log')
            
            baseline_source_text = "✅ Corrigé" if comp['baseline_source'] == 'corrected' else ("📁 Dossier" if comp['baseline_source'] == 'existing' else "📄 Log")
            dspy_source_text = "✅ Corrigé" if comp['dspy_source'] == 'corrected' else ("📁 Dossier" if comp['dspy_source'] == 'existing' else "📄 Log")
            
            html += f'''
                    <tr>
                        <td rowspan="5" style="font-weight: bold; vertical-align: middle;">{model.replace('_', ' ').title()}</td>
                        <td><strong>Précision Globale (%)</strong></td>
                        <td>{prec_baseline:.2f}%</td>
                        <td>{prec_dspy:.2f}%</td>
                        <td class="{improvement_class}">{improvement_str}</td>
                        <td><span class="source-badge {baseline_source_class}">{baseline_source_text}</span></td>
                        <td><span class="source-badge {dspy_source_class}">{dspy_source_text}</span></td>
                    </tr>
'''
            
            # Taux exploitabilité
            expl_baseline = baseline['taux_exploitabilite']
            expl_dspy = dspy['taux_exploitabilite']
            expl_improvement = calculate_improvement(expl_baseline, expl_dspy)
            
            improvement_class = 'improvement-neutral'
            if expl_improvement is not None:
                if expl_improvement > 0:
                    improvement_class = 'improvement-positive'
                elif expl_improvement < 0:
                    improvement_class = 'improvement-negative'
            
            improvement_str = f"{expl_improvement:+.2f}%" if expl_improvement is not None else "N/A"
            
            html += f'''
                    <tr>
                        <td>Taux Exploitabilité (%)</td>
                        <td>{expl_baseline:.2f}%</td>
                        <td>{expl_dspy:.2f}%</td>
                        <td class="{improvement_class}">{improvement_str}</td>
                        <td><span class="source-badge {baseline_source_class}">{baseline_source_text}</span></td>
                        <td><span class="source-badge {dspy_source_class}">{dspy_source_text}</span></td>
                    </tr>
'''
            
            # Participations validables
            valid_baseline = baseline['taux_participations_validables']
            valid_dspy = dspy['taux_participations_validables']
            valid_improvement = calculate_improvement(valid_baseline, valid_dspy) if valid_baseline > 0 else None
            
            improvement_class = 'improvement-neutral'
            if valid_improvement is not None:
                if valid_improvement > 0:
                    improvement_class = 'improvement-positive'
                elif valid_improvement < 0:
                    improvement_class = 'improvement-negative'
            
            improvement_str = f"{valid_improvement:+.2f}%" if valid_improvement is not None else "N/A"
            
            html += f'''
                    <tr>
                        <td>Participations Validables (%)</td>
                        <td>{valid_baseline:.2f}%</td>
                        <td>{valid_dspy:.2f}%</td>
                        <td class="{improvement_class}">{improvement_str}</td>
                        <td><span class="source-badge {baseline_source_class}">{baseline_source_text}</span></td>
                        <td><span class="source-badge {dspy_source_class}">{dspy_source_text}</span></td>
                    </tr>
'''
            
            # Red flags
            html += f'''
                    <tr>
                        <td>Red Flags</td>
                        <td>{baseline['nombre_red_flags']}</td>
                        <td>{dspy['nombre_red_flags']}</td>
                        <td class="improvement-{'positive' if dspy['nombre_red_flags'] < baseline['nombre_red_flags'] else ('negative' if dspy['nombre_red_flags'] > baseline['nombre_red_flags'] else 'neutral')}">{dspy['nombre_red_flags'] - baseline['nombre_red_flags']:+d}</td>
                        <td><span class="source-badge {baseline_source_class}">{baseline_source_text}</span></td>
                        <td><span class="source-badge {dspy_source_class}">{dspy_source_text}</span></td>
                    </tr>
'''
            
            # Documents
            baseline_limitation_note = ""
            dspy_limitation_note = ""
            if baseline.get('limitation_impossible', False):
                baseline_limitation_note = f" ⚠️ ({baseline.get('documents_originaux', 0)} docs)"
            if dspy.get('limitation_impossible', False):
                dspy_limitation_note = f" ⚠️ ({dspy.get('documents_originaux', 0)} docs)"
            
            html += f'''
                    <tr>
                        <td>Documents (limité à 50)</td>
                        <td>{baseline['documents_total']}{baseline_limitation_note}</td>
                        <td>{dspy['documents_total']}{dspy_limitation_note}</td>
                        <td>{dspy['documents_total'] - baseline['documents_total']:+d}</td>
                        <td><span class="source-badge {baseline_source_class}">{baseline_source_text}</span></td>
                        <td><span class="source-badge {dspy_source_class}">{dspy_source_text}</span></td>
                    </tr>
'''
            
            # Ligne de séparation
            html += '''
                    <tr style="height: 10px; background: #f8f9fa;"><td colspan="7"></td></tr>
'''
        
        html += '''
                </tbody>
            </table>
        </div>
'''
    
    # Statistiques globales
    if total_improvements['precision']:
        avg_prec = sum(total_improvements['precision']) / len(total_improvements['precision'])
        best_prec = max(total_improvements['precision'])
        worst_prec = min(total_improvements['precision'])
        
        html += f'''
        <div class="comparison-section">
            <h2 style="color: #667eea; margin-bottom: 20px;">📊 Statistiques Globales</h2>
            <div class="stats-grid">
                <div class="stat-card">
                    <h3>{avg_prec:+.2f}%</h3>
                    <p>Amélioration Moyenne Précision</p>
                </div>
                <div class="stat-card">
                    <h3>{best_prec:+.2f}%</h3>
                    <p>Meilleure Amélioration</p>
                </div>
                <div class="stat-card">
                    <h3>{worst_prec:+.2f}%</h3>
                    <p>Pire Changement</p>
                </div>
            </div>
        </div>
'''
    
    # Top améliorations
    improvements_list = []
    for comp in comparisons:
        baseline = comp['baseline']
        dspy = comp['dspy']
        improvement = calculate_improvement(baseline['precision_globale'], dspy['precision_globale'])
        if improvement is not None:
            improvements_list.append({
                'model': comp['model'],
                'campaign': comp['campaign'],
                'improvement': improvement,
                'baseline': baseline['precision_globale'],
                'dspy': dspy['precision_globale']
            })
    
    improvements_list.sort(key=lambda x: x['improvement'], reverse=True)
    
    if improvements_list:
        html += '''
        <div class="comparison-section">
            <h2 style="color: #667eea; margin-bottom: 20px;">🏆 Top 5 Améliorations de Précision</h2>
            <table class="comparison-table">
                <thead>
                    <tr>
                        <th>Rang</th>
                        <th>Modèle</th>
                        <th>Campagne</th>
                        <th>Baseline</th>
                        <th>DSPy</th>
                        <th>Amélioration</th>
                    </tr>
                </thead>
                <tbody>
'''
        
        for idx, imp in enumerate(improvements_list[:5], 1):
            html += f'''
                    <tr>
                        <td>{idx}</td>
                        <td><strong>{imp['model'].replace('_', ' ').title()}</strong></td>
                        <td>{imp['campaign'].upper()}</td>
                        <td>{imp['baseline']:.2f}%</td>
                        <td>{imp['dspy']:.2f}%</td>
                        <td class="improvement-positive">{imp['improvement']:+.2f}%</td>
                    </tr>
'''
        
        html += '''
                </tbody>
            </table>
        </div>
'''
    
    html += '''
        <div class="footer">
            <p><strong>Rapport généré automatiquement - VERSION CORRIGÉE</strong></p>
            <p style="margin-top: 10px; font-size: 0.9em;">
                Les métriques ont été recalculées avec la validation correcte pour numero_serie et autres champs.
                Les résultats originaux n'ont pas été modifiés.
            </p>
        </div>
    </div>
</body>
</html>
'''
    
    return html

def main():
    html = generate_comparison_html_report()
    
    # Sauvegarder
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    output_path = Path(f'analysis/comparaison_baseline_vs_dspy_corrige_{timestamp}.html')
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(html)
    
    print()
    print("=" * 80)
    print("✅ RAPPORT HTML GÉNÉRÉ AVEC SUCCÈS")
    print("=" * 80)
    print(f"📁 Rapport : {output_path}")

if __name__ == '__main__':
    main()

