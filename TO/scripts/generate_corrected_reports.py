#!/usr/bin/env python3
"""
Script pour générer des rapports HTML corrigés à partir des résultats corrigés
- Utilise les dossiers *_corrected créés par recalculate_metrics_with_validation.py
- Génère des rapports avec mention explicite "VERSION CORRIGÉE"
- Ne modifie pas les rapports originaux
"""

import json
import base64
from pathlib import Path
from collections import defaultdict
from datetime import datetime
import sys

# Ajouter le chemin du projet pour importer les fonctions utiles
sys.path.insert(0, str(Path(__file__).parent.parent))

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
        print(f"⚠️  Erreur encodage {image_path}: {e}")
        return ""

def load_campaign_data_from_corrected(results_dir, model, campaign):
    """Charge les données d'une campagne depuis les dossiers corrigés"""
    # Chercher d'abord dans les dossiers *_corrected
    possible_dirs = [
        results_dir / model / f'{campaign}_corrected',
        results_dir / model / f'{campaign}_multi_docs_max40_corrected',
        results_dir / model / f'{campaign}_multi_docs_max50_corrected',
        results_dir / model / f'{campaign}_multi_docs_optimized_max40_corrected',
        results_dir / model / f'{campaign}_multi_docs_optimized_max50_corrected',
    ]
    
    for campaign_dir in possible_dirs:
        if campaign_dir.exists():
            summary_file = campaign_dir / 'campaign_summary.json'
            if summary_file.exists():
                try:
                    with open(summary_file, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                        # Vérifier que c'est bien une version corrigée
                        if data.get('_recalculated_with_validation'):
                            return data
                except Exception as e:
                    print(f"  ⚠️  Erreur lecture {summary_file}: {e}")
                    continue
    
    return None

def get_field_performance(data):
    """Extrait les performances par champ"""
    if 'performance_par_champ' not in data:
        return {}
    return data['performance_par_champ']

def calculate_required_fields_precision(data):
    """Calcule la précision sur les champs obligatoires uniquement"""
    field_perf = get_field_performance(data)
    if not field_perf:
        return None, 0
    
    metadata_fields = {'facture_filename', 'code_barre_emballage_filename', 'numero_serie'}
    optional_fields = {'email', 'telephone', 'iban', 'complement_adresse'}
    
    required_fields = {}
    total_correct = 0
    total_evaluated = 0
    
    for field, perf in field_perf.items():
        if field in metadata_fields:
            continue
        if field not in optional_fields:
            required_fields[field] = perf
            if isinstance(perf, dict):
                total_correct += perf.get('nombre_correct', 0)
                total_evaluated += perf.get('nombre_evalue', 0)
    
    if total_evaluated == 0:
        return None, 0
    
    precision = (total_correct / total_evaluated) * 100
    return required_fields, min(precision, 100.0)

def calculate_required_fields_completion(data):
    """Calcule la complétion sur les champs obligatoires"""
    field_perf = get_field_performance(data)
    if not field_perf:
        return 0.0
    
    metadata_fields = {'facture_filename', 'code_barre_emballage_filename', 'numero_serie'}
    optional_fields = {'email', 'telephone', 'iban', 'complement_adresse'}
    
    total_expected = 0
    total_extracted = 0
    
    for field, perf in field_perf.items():
        if field in metadata_fields:
            continue
        if field not in optional_fields:
            if isinstance(perf, dict):
                total_expected += perf.get('nombre_evalue', 0)
                total_extracted += perf.get('nombre_extrait', 0)
    
    if total_expected == 0:
        return 0.0
    
    completion = (total_extracted / total_expected) * 100
    return min(completion, 100.0)

def find_all_corrected_results():
    """Trouve tous les dossiers de résultats corrigés"""
    corrected_dirs = []
    
    # Chercher dans tous les emplacements
    base_directories = [
        Path('results_onyxia/logs_analys'),
        Path('results_onyxia/results'),
        Path('results'),
        Path('results_dspy'),
    ]
    
    for base_dir in base_directories:
        if not base_dir.exists():
            continue
        
        # Chercher tous les dossiers *_corrected
        for corrected_dir in base_dir.rglob('*_corrected'):
            if not corrected_dir.is_dir():
                continue
            
            summary_file = corrected_dir / 'campaign_summary.json'
            if not summary_file.exists():
                continue
            
            try:
                with open(summary_file, 'r') as f:
                    summary = json.load(f)
                    if summary.get('_recalculated_with_validation'):
                        # Déterminer modèle et campagne
                        parts = corrected_dir.parts
                        model = 'unknown'
                        campaign = corrected_dir.name.replace('_corrected', '')
                        
                        for part in parts:
                            if part in ['gemini_flash_2_0', 'gemini_flash_2_5', 'gemini_pro_2_5', 
                                       'claude_sonnet_4_5', 'gemini_flash_2_0_dspy', 'gemini_flash_2_5_dspy',
                                       'gemini_pro_2_5_dspy', 'claude_sonnet_4_5_dspy']:
                                model = part
                                break
                        
                        corrected_dirs.append({
                            'path': corrected_dir,
                            'model': model,
                            'campaign': campaign,
                            'base_dir': base_dir,
                            'summary': summary
                        })
            except:
                continue
    
    return corrected_dirs

def generate_corrected_html_report(corrected_results, output_path):
    """Génère un rapport HTML à partir des résultats corrigés"""
    
    # Organiser les données par modèle et campagne
    all_data = defaultdict(dict)
    
    for result_info in corrected_results:
        model = result_info['model']
        campaign = result_info['campaign']
        all_data[model][campaign] = result_info['summary']
    
    if not all_data:
        print("⚠️  Aucune donnée corrigée trouvée")
        return
    
    # Calculer les statistiques globales
    total_participations = 0
    total_campaigns = 0
    best_precision = 0
    best_model = None
    total_corrections = 0
    
    for model, campaigns_data in all_data.items():
        for campaign, data in campaigns_data.items():
            total_participations += data.get('nombre_participations', 0)
            total_campaigns += 1
            precision = data.get('precision_globale', 0) * 100
            if precision > best_precision:
                best_precision = precision
                best_model = model
            total_corrections += data.get('_total_corrections', 0)
    
    # Calculer les moyennes globales par modèle
    model_averages = {}
    for model in all_data.keys():
        precisions = []
        completions = []
        required_precisions = []
        required_completions = []
        
        for campaign, data in all_data[model].items():
            precisions.append(min(data.get('precision_globale', 0) * 100, 100.0))
            completions.append(min(data.get('taux_exploitabilite', 0) * 100, 100.0))
            
            req_prec, req_prec_val = calculate_required_fields_precision(data)
            req_comp = calculate_required_fields_completion(data)
            if req_prec is not None:
                required_precisions.append(min(req_prec_val, 100.0))
            if req_comp > 0:
                required_completions.append(min(req_comp, 100.0))
        
        model_averages[model] = {
            'precision_avg': sum(precisions) / len(precisions) if precisions else 0,
            'completion_avg': sum(completions) / len(completions) if completions else 0,
            'required_precision_avg': sum(required_precisions) / len(required_precisions) if required_precisions else 0,
            'required_completion_avg': sum(required_completions) / len(required_completions) if required_completions else 0,
        }
    
    # Générer le HTML
    html = generate_html_content_corrected(
        all_data, model_averages, total_participations, total_campaigns, 
        best_precision, best_model, total_corrections
    )
    
    # Sauvegarder
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(html)
    
    print(f"✅ Rapport HTML corrigé généré: {output_path}")

def generate_html_content_corrected(all_data, model_averages, total_participations, total_campaigns, best_precision, best_model, total_corrections):
    """Génère le contenu HTML avec mention de la version corrigée"""
    
    timestamp = datetime.now().strftime('%d/%m/%Y à %H:%M')
    
    # Couleurs pour les campagnes
    campaign_colors = {
        'beko': '#FF6B6B',
        'nathan': '#4ECDC4',
        'speedy': '#45B7D1',
        'vileda': '#FFA07A',
        'weber': '#98D8C8'
    }
    
    campaign_descriptions = {
        'beko': 'Campagne Beko - Électroménager',
        'nathan': 'Campagne Nathan - Éditions',
        'speedy': 'Campagne Speedy - Automobile',
        'vileda': 'Campagne Vileda - Produits ménagers',
        'weber': 'Campagne Weber - Barbecues'
    }
    
    html = f'''<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Rapport d'Évaluation Multi-Modèles - VERSION CORRIGÉE</title>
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
            max-width: 1400px;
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
        
        .campaign-section {{
            margin: 40px;
            padding: 30px;
            background: #f8f9fa;
            border-radius: 10px;
            border-left: 5px solid;
        }}
        
        .model-comparison {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
            gap: 20px;
            margin-top: 20px;
        }}
        
        .model-card {{
            background: white;
            padding: 20px;
            border-radius: 10px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
        }}
        
        .model-card h4 {{
            color: #667eea;
            margin-bottom: 15px;
            font-size: 1.3em;
        }}
        
        .metric-row {{
            display: flex;
            justify-content: space-between;
            padding: 10px 0;
            border-bottom: 1px solid #eee;
        }}
        
        .metric-label {{
            font-weight: 600;
            color: #555;
        }}
        
        .metric-value {{
            font-weight: bold;
            color: #667eea;
        }}
        
        .footer {{
            background: #f8f9fa;
            padding: 30px;
            text-align: center;
            color: #666;
            border-top: 2px solid #eee;
        }}
        
        table {{
            width: 100%;
            border-collapse: collapse;
            margin: 20px 0;
        }}
        
        th, td {{
            padding: 12px;
            text-align: left;
            border-bottom: 1px solid #ddd;
        }}
        
        th {{
            background: #667eea;
            color: white;
            font-weight: 600;
        }}
        
        tr:hover {{
            background: #f5f5f5;
        }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>📊 Rapport d'Évaluation Multi-Modèles</h1>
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
                <h3>{total_campaigns}</h3>
                <p>Campagnes Évaluées</p>
            </div>
            <div class="stat-card">
                <h3>{total_participations}</h3>
                <p>Participations Analysées</p>
            </div>
            <div class="stat-card">
                <h3>{best_precision:.1f}%</h3>
                <p>Meilleure Précision ({best_model})</p>
            </div>
            <div class="stat-card">
                <h3>{total_corrections}</h3>
                <p>Corrections Appliquées</p>
            </div>
        </div>
'''
    
    # Ajouter les sections par campagne
    campaigns = ['beko', 'nathan', 'speedy', 'vileda', 'weber']
    section_num = 1
    
    for campaign in campaigns:
        if not any(campaign in data for data in all_data.values()):
            continue
        
        color = campaign_colors.get(campaign, '#667eea')
        description = campaign_descriptions.get(campaign, f'Campagne {campaign.upper()}')
        
        html += f'''
        <div class="campaign-section" style="border-left-color: {color};">
            <h2 style="color: {color}; margin-bottom: 20px;">
                {section_num}. {description.upper()}
            </h2>
            <div class="model-comparison">
'''
        
        for model in sorted(all_data.keys()):
            if campaign not in all_data[model]:
                continue
            
            data = all_data[model][campaign]
            precision = data.get('precision_globale', 0) * 100
            exploitability = data.get('taux_exploitabilite', 0) * 100
            participations = data.get('nombre_participations', 0)
            documents = data.get('nombre_documents_total', 0)
            corrections = data.get('_total_corrections', 0)
            
            req_prec, req_prec_val = calculate_required_fields_precision(data)
            req_comp = calculate_required_fields_completion(data)
            
            html += f'''
                <div class="model-card">
                    <h4>{model.replace('_', ' ').title()}</h4>
                    <div class="metric-row">
                        <span class="metric-label">Précision Globale</span>
                        <span class="metric-value">{precision:.2f}%</span>
                    </div>
                    <div class="metric-row">
                        <span class="metric-label">Taux Exploitabilité</span>
                        <span class="metric-value">{exploitability:.2f}%</span>
                    </div>
                    {f'<div class="metric-row"><span class="metric-label">Précision Champs Obligatoires</span><span class="metric-value">{req_prec_val:.2f}%</span></div>' if req_prec else ''}
                    {f'<div class="metric-row"><span class="metric-label">Complétion Champs Obligatoires</span><span class="metric-value">{req_comp:.2f}%</span></div>' if req_comp > 0 else ''}
                    <div class="metric-row">
                        <span class="metric-label">Participations</span>
                        <span class="metric-value">{participations}</span>
                    </div>
                    <div class="metric-row">
                        <span class="metric-label">Documents</span>
                        <span class="metric-value">{documents}</span>
                    </div>
                    {f'<div class="metric-row" style="background: #FFF3CD; padding: 10px; border-radius: 5px; margin-top: 10px;"><span class="metric-label">🔧 Corrections</span><span class="metric-value">{corrections}</span></div>' if corrections > 0 else ''}
                </div>
'''
        
        html += '''
            </div>
        </div>
'''
        section_num += 1
    
    # Tableau comparatif global
    html += '''
        <div class="campaign-section">
            <h2 style="color: #667eea; margin-bottom: 20px;">📈 Comparaison Globale des Modèles</h2>
            <table>
                <thead>
                    <tr>
                        <th>Modèle</th>
                        <th>Précision Moyenne</th>
                        <th>Exploitabilité Moyenne</th>
                        <th>Précision Champs Obligatoires</th>
                        <th>Complétion Champs Obligatoires</th>
                    </tr>
                </thead>
                <tbody>
'''
    
    for model in sorted(all_data.keys()):
        avg = model_averages.get(model, {})
        html += f'''
                    <tr>
                        <td><strong>{model.replace('_', ' ').title()}</strong></td>
                        <td>{avg.get('precision_avg', 0):.2f}%</td>
                        <td>{avg.get('completion_avg', 0):.2f}%</td>
                        <td>{avg.get('required_precision_avg', 0):.2f}%</td>
                        <td>{avg.get('required_completion_avg', 0):.2f}%</td>
                    </tr>
'''
    
    html += '''
                </tbody>
            </table>
        </div>
        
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
    print("=" * 80)
    print("GÉNÉRATION DES RAPPORTS CORRIGÉS")
    print("=" * 80)
    print()
    print("🔒 MODE SÉCURISÉ - Les rapports originaux ne seront PAS modifiés")
    print("   ✓ Utilisation des résultats corrigés (*_corrected)")
    print("   ✓ Génération de rapports avec mention 'VERSION CORRIGÉE'")
    print()
    
    # Trouver tous les résultats corrigés
    corrected_results = find_all_corrected_results()
    
    if not corrected_results:
        print("❌ Aucun résultat corrigé trouvé")
        print("   Exécutez d'abord: python scripts/recalculate_metrics_with_validation.py")
        return
    
    print(f"📁 Résultats corrigés trouvés: {len(corrected_results)}")
    print()
    
    # Grouper par emplacement pour générer plusieurs rapports
    by_location = defaultdict(list)
    for result in corrected_results:
        path_str = str(result['base_dir'])
        if 'results_onyxia/logs_analys' in path_str:
            loc = 'logs_analys'
        elif 'results_onyxia/results' in path_str:
            loc = 'results_onyxia'
        elif 'results_dspy' in path_str:
            loc = 'dspy'
        elif 'results/' in path_str and 'results_onyxia' not in path_str:
            loc = 'results'
        else:
            loc = 'general'
        
        by_location[loc].append(result)
    
    # Générer un rapport pour chaque emplacement
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    
    for location, results in by_location.items():
        if not results:
            continue
        
        output_path = Path(f'analysis/rapport_evaluations_corrige_{location}_{timestamp}.html')
        
        print(f"📊 Génération rapport pour {location}...")
        print(f"   {len(results)} campagnes corrigées")
        
        generate_corrected_html_report(results, output_path)
        print()
    
    print("=" * 80)
    print("✅ RAPPORTS CORRIGÉS GÉNÉRÉS AVEC SUCCÈS")
    print("=" * 80)
    print()
    print("📁 Les rapports sont dans le dossier analysis/")
    print("   Format: rapport_evaluations_corrige_<location>_<timestamp>.html")

if __name__ == '__main__':
    main()

