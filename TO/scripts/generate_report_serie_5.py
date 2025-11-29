#!/usr/bin/env python3
"""
Script pour générer un rapport HTML d'évaluation multi-modèles
à partir des résultats dans data/results_serie_5/results/
"""

import json
import base64
from pathlib import Path
from collections import defaultdict
from datetime import datetime

def encode_image_to_base64(image_path: Path) -> str:
    """Encode une image en base64 pour l'inclure directement dans le HTML."""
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
        print(f"⚠️  Erreur lors de l'encodage de {image_path}: {e}")
        return ""

def load_campaign_data(results_dir, model, campaign):
    """Charge les données d'une campagne - cherche uniquement les dossiers se terminant par 20251109_221826"""
    model_dir = results_dir / model
    if not model_dir.exists():
        return None
    
    # Chercher uniquement les dossiers qui se terminent par 20251109_221826
    campaign_pattern = f'{campaign}_multi_docs_20251109_221826'
    campaign_dir = model_dir / campaign_pattern
    
    if not campaign_dir.exists() or not campaign_dir.is_dir():
        return None
    
    summary_file = campaign_dir / 'campaign_summary.json'
    if not summary_file.exists():
        return None
    
    try:
        with open(summary_file, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        print(f"  ⚠️  Erreur lecture {summary_file}: {e}")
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
    
    # Liste des champs obligatoires (exclure metadata et optionnels)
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
                correct = perf.get('nombre_corrects', perf.get('correct', 0))
                evaluated = perf.get('nombre_evaluations', perf.get('evaluated', 0))
                total_correct += correct
                total_evaluated += evaluated
    
    if total_evaluated == 0:
        return required_fields, 0
    
    precision = (total_correct / total_evaluated) * 100
    return required_fields, precision

def calculate_required_fields_completion(data):
    """Calcule la complétion sur les champs obligatoires uniquement"""
    field_perf = get_field_performance(data)
    if not field_perf:
        return 0
    
    metadata_fields = {'facture_filename', 'code_barre_emballage_filename', 'numero_serie'}
    optional_fields = {'email', 'telephone', 'iban', 'complement_adresse'}
    
    total_extracted = 0
    total_expected = 0
    
    for field, perf in field_perf.items():
        if field in metadata_fields:
            continue
        if field not in optional_fields:
            if isinstance(perf, dict):
                extracted = perf.get('nombre_presents', perf.get('extracted', 0))
                expected = perf.get('nombre_attendus', perf.get('expected', 0))
                total_extracted += extracted
                total_expected += expected
    
    if total_expected == 0:
        return 0
    
    completion = (total_extracted / total_expected) * 100
    return min(completion, 100.0)

def get_difficult_fields(data, limit=3):
    """Retourne les champs les plus difficiles"""
    field_perf = get_field_performance(data)
    if not field_perf:
        return []
    
    metadata_fields = {'facture_filename', 'code_barre_emballage_filename', 'numero_serie'}
    
    field_scores = []
    for field, perf in field_perf.items():
        if field in metadata_fields:
            continue
        if isinstance(perf, dict):
            correct = perf.get('nombre_corrects', perf.get('correct', 0))
            evaluated = perf.get('nombre_evaluations', perf.get('evaluated', 0))
            if evaluated > 0:
                precision = (correct / evaluated) * 100
                field_scores.append((field, precision))
    
    field_scores.sort(key=lambda x: x[1])
    difficult = [f"{f}({p:.0f}%)" for f, p in field_scores[:limit] if p == 0]
    return difficult

def generate_html_report(results_dir, output_path):
    """Génère le rapport HTML complet"""
    
    # Détecter automatiquement les modèles disponibles
    models = []
    if (results_dir / 'gemini_flash_2_0').exists():
        models.append('gemini_flash_2_0')
    if (results_dir / 'gemini_flash_2_5').exists():
        models.append('gemini_flash_2_5')
    if (results_dir / 'gemini_pro_2_5').exists():
        models.append('gemini_pro_2_5')
    if (results_dir / 'claude_sonnet_4_5').exists():
        models.append('claude_sonnet_4_5')
    
    if not models:
        print(f"⚠️  Aucun modèle trouvé dans {results_dir}")
        return
    
    campaigns = ['beko', 'nathan', 'speedy', 'vileda', 'weber']
    
    all_data = {}
    for model in models:
        model_dir = results_dir / model
        if not model_dir.exists():
            continue
        
        all_data[model] = {}
        for campaign in campaigns:
            data = load_campaign_data(results_dir, model, campaign)
            if data:
                all_data[model][campaign] = data
    
    # Calculer les statistiques globales
    total_participations = 0
    total_campaigns = 0
    best_precision = 0
    best_model = None
    
    for model, campaigns_data in all_data.items():
        for campaign, data in campaigns_data.items():
            total_participations += data.get('nombre_participations', 0)
            total_campaigns += 1
            precision = data.get('precision_globale', 0) * 100
            if precision > best_precision:
                best_precision = precision
                best_model = model
    
    # Calculer les moyennes globales par modèle
    model_averages = {}
    for model in models:
        if model not in all_data:
            continue
        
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
    
    # Générer le HTML - créer notre propre version pour éviter les erreurs
    html = generate_html_content_serie5(all_data, model_averages, total_participations, total_campaigns, best_precision, best_model)
    
    # Sauvegarder
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(html)
    
    print(f"✅ Rapport HTML généré: {output_path}")

def generate_campaign_section_serie5(campaign, all_data, color, description, section_num):
    """Génère la section HTML pour une campagne - version série 5 avec support multi-documents"""
    from generate_evaluation_report_new import calculate_required_fields_precision, calculate_required_fields_completion, get_difficult_fields, get_field_performance
    
    # Utiliser nombre_participations au lieu de nombre_documents_total
    total_participations = 0
    for model_data in all_data.values():
        if campaign in model_data:
            total_participations += model_data[campaign].get('nombre_participations', 0)
    
    models_data = {}
    # Inclure tous les modèles disponibles
    for model in all_data.keys():
        if campaign in all_data[model]:
            models_data[model] = all_data[model][campaign]
    
    model_rankings = []
    for model, data in models_data.items():
        _, req_precision = calculate_required_fields_precision(data)
        model_rankings.append((model, req_precision, data))
    
    model_rankings.sort(key=lambda x: x[1], reverse=True)
    
    model_cards = []
    for rank, (model, req_precision, data) in enumerate(model_rankings, 1):
        precision_global = min(data.get('precision_globale', 0) * 100, 100.0)
        completion_global = min(data.get('taux_exploitabilite', 0) * 100, 100.0)
        req_completion = calculate_required_fields_completion(data)
        difficult_fields = get_difficult_fields(data, limit=3)
        
        model_name = model.replace('_', ' ').title()
        model_color = '#764ba2' if 'flash' in model else '#667eea'
        
        req_fields, _ = calculate_required_fields_precision(data)
        total_evaluated = sum(perf.get('nombre_evaluations', perf.get('evaluated', 0)) for perf in req_fields.values() if isinstance(perf, dict)) if req_fields else 0
        
        # Afficher les performances par type de document (facture, code_barres, etc.)
        performance_par_type = data.get('performance_par_type', {})
        type_docs_html = ''
        if performance_par_type:
            type_docs_html = '<div style="margin-top: 15px; padding: 12px; background: #f9f9f9; border-radius: 8px; border-left: 3px solid #4ECDC4;">'
            type_docs_html += '<div style="font-size: 0.9em; font-weight: bold; color: #4ECDC4; margin-bottom: 8px;">📄 Performances par Type de Document</div>'
            for doc_type, perf_type in performance_par_type.items():
                type_name = doc_type.replace('_', ' ').title()
                nb_docs = perf_type.get('nombre_documents', 0)
                precision_type = perf_type.get('precision_moyenne', 0) * 100
                completion_type = perf_type.get('taux_completion', 0) * 100
                type_docs_html += f'''
                <div style="margin-top: 8px; padding: 8px; background: white; border-radius: 5px;">
                    <strong>{type_name}:</strong> {nb_docs} documents | 
                    Précision: <span style="color: {'#4caf50' if precision_type >= 30 else '#ff9800' if precision_type >= 15 else '#f44336'}">{precision_type:.1f}%</span> | 
                    Complétion: <span style="color: {'#4caf50' if completion_type >= 70 else '#ff9800' if completion_type >= 50 else '#f44336'}">{completion_type:.1f}%</span>
                </div>'''
            type_docs_html += '</div>'
        
        card = f'''
    <div class="model-card" style="border-left-color: {model_color};">
        <div class="model-name" style="color: {model_color};">
            {model_name}
            <span class="badge rank-{rank}">#{rank}</span>
        </div>
        
        <div style="background: #f0f7ff; padding: 12px; border-radius: 8px; margin-bottom: 12px; border-left: 3px solid #2196f3;">
            <div style="font-size: 0.9em; font-weight: bold; color: #2196f3; margin-bottom: 8px;">📌 Champs Obligatoires ({total_evaluated} champs)</div>
            <div class="metric-row" style="border: none; padding: 4px 0;">
                <span class="metric-label">Précision</span>
                <span class="metric-value {'good' if req_precision >= 40 else 'medium' if req_precision >= 20 else 'bad'}">{req_precision:.2f}%</span>
            </div>
            <div class="metric-row" style="border: none; padding: 4px 0;">
                <span class="metric-label">Complétion</span>
                <span class="metric-value {'good' if req_completion >= 70 else 'medium' if req_completion >= 50 else 'bad'}">{req_completion:.2f}%</span>
            </div>
        </div>
        
        <div style="font-size: 0.85em; color: #999; margin-bottom: 8px;">📊 Métriques Globales (tous champs)</div>
        
        <div class="metric-row">
            <span class="metric-label">Précision Moyenne</span>
            <span class="metric-value">{precision_global:.2f}%</span>
        </div>
        
        <div class="metric-row">
            <span class="metric-label">Complétion Moyenne</span>
            <span class="metric-value">{completion_global:.2f}%</span>
        </div>
        
        <div class="metric-row">
            <span class="metric-label">Exploitabilité</span>
            <span class="metric-value good">{completion_global:.1f}%</span>
        </div>
        
        {type_docs_html}
        
        {f'<div style="margin-top: 15px; font-size: 0.85em; color: #666;"><strong>Champs difficiles:</strong><br><span style="font-size: 0.9em;">{", ".join(difficult_fields[:3])}</span></div>' if difficult_fields else ''}
    </div>'''
        model_cards.append(card)
    
    common_problematic = []
    all_fields_perf = {}
    for model, data in models_data.items():
        field_perf = get_field_performance(data)
        for field, perf in field_perf.items():
            if field not in all_fields_perf:
                all_fields_perf[field] = []
            if isinstance(perf, dict):
                correct = perf.get('nombre_corrects', perf.get('correct', 0))
                evaluated = perf.get('nombre_evaluations', perf.get('evaluated', 0))
                if evaluated > 0:
                    precision = (correct / evaluated) * 100
                    all_fields_perf[field].append(precision)
    
    for field, precisions in all_fields_perf.items():
        if all(p == 0 for p in precisions) and len(precisions) == len(models_data):
            common_problematic.append(field)
    
    problematic_html = ''
    if common_problematic:
        problematic_html = f'''
        <div class="insight-box danger">
            <div class="insight-title">🔴 Champs Problématiques Communs</div>
            <p>Les champs suivants posent des difficultés à <strong>tous les modèles</strong> sur cette campagne :</p>
            <ul style="padding-left: 20px; margin-top: 10px; line-height: 1.8;">
                {''.join(f'<li><strong>{field}</strong></li>' for field in common_problematic[:5])}
            </ul>
        </div>'''
    
    section = f'''
    <div class="section">
        <h2 class="section-title">
            <span class="section-number">{section_num}</span>
            Campagne {campaign.upper()}
        </h2>
        
        <div class="campaign-card">
            <div class="campaign-header" style="border-bottom-color: {color};">
                <div>
                    <div class="campaign-title" style="color: {color};">
                        {campaign.upper()}
                    </div>
                    <div class="campaign-description">{description}</div>
                </div>
                <div style="text-align: right;">
                    <div style="font-size: 2em; font-weight: bold; color: {color};">
                        {total_participations}
                    </div>
                    <div style="font-size: 0.9em; color: #666;">participations</div>
                </div>
            </div>
            
            <div class="model-comparison">
                {''.join(model_cards)}
            </div>
        </div>
        {problematic_html}
    </div>'''
    
    return section

def generate_html_content_serie5(all_data, model_averages, total_participations, total_campaigns, best_precision, best_model):
    """Génère le contenu HTML complet - version adaptée pour série 5"""
    from generate_evaluation_report_new import generate_global_comparison, find_and_encode_images_in_html
    
    # Lire le template HTML de base
    template_file = Path('analysis_dspy/rapport_evaluations_multi_modeles_dspy.html')
    if template_file.exists():
        with open(template_file, 'r', encoding='utf-8') as f:
            html_template = f.read()
    else:
        html_template = '''<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Rapport d'Évaluation - Analyses Multi-Modèles</title>
</head>
<body>
</body>
</html>'''
    
    # Extraire le style CSS
    style_start = html_template.find('<style>')
    style_end = html_template.find('</style>')
    if style_start != -1 and style_end != -1:
        css_style = html_template[style_start:style_end + 8]
    else:
        # CSS complet pour le rapport si le template n'existe pas
        css_style = '''<style>
* {
    margin: 0;
    padding: 0;
    box-sizing: border-box;
}

body {
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
    line-height: 1.6;
    color: #333;
    background: #f5f5f5;
    padding: 20px;
}

.container {
    max-width: 1200px;
    margin: 0 auto;
    background: white;
    padding: 40px;
    border-radius: 10px;
    box-shadow: 0 2px 10px rgba(0,0,0,0.1);
}

header {
    text-align: center;
    margin-bottom: 40px;
    padding-bottom: 30px;
    border-bottom: 3px solid #2196f3;
}

header h1 {
    font-size: 2.5em;
    color: #2196f3;
    margin-bottom: 10px;
}

.stats-bar {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
    gap: 20px;
    margin-bottom: 40px;
}

.stat-card {
    background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
    color: white;
    padding: 25px;
    border-radius: 10px;
    text-align: center;
    box-shadow: 0 4px 6px rgba(0,0,0,0.1);
}

.stat-value {
    font-size: 2.5em;
    font-weight: bold;
    margin-bottom: 10px;
}

.stat-label {
    font-size: 0.9em;
    opacity: 0.9;
}

.content {
    margin-top: 40px;
}

.section {
    margin-bottom: 50px;
    padding: 30px;
    background: #fafafa;
    border-radius: 10px;
    border-left: 5px solid #2196f3;
}

.section-title {
    font-size: 1.8em;
    color: #2196f3;
    margin-bottom: 25px;
    display: flex;
    align-items: center;
    gap: 15px;
}

.section-number {
    background: #2196f3;
    color: white;
    width: 40px;
    height: 40px;
    border-radius: 50%;
    display: flex;
    align-items: center;
    justify-content: center;
    font-weight: bold;
    font-size: 1.2em;
}

.insight-box {
    background: white;
    padding: 20px;
    border-radius: 8px;
    margin-bottom: 20px;
    border-left: 4px solid #2196f3;
    box-shadow: 0 2px 4px rgba(0,0,0,0.05);
}

.insight-box.warning {
    border-left-color: #ff9800;
    background: #fff9e6;
}

.insight-box.success {
    border-left-color: #4caf50;
    background: #e8f5e9;
}

.insight-box.danger {
    border-left-color: #f44336;
    background: #ffebee;
}

.insight-title {
    font-size: 1.2em;
    font-weight: bold;
    margin-bottom: 10px;
    color: #2196f3;
}

.model-card {
    background: white;
    padding: 20px;
    border-radius: 8px;
    border-left: 4px solid #667eea;
    box-shadow: 0 2px 4px rgba(0,0,0,0.05);
    margin-bottom: 20px;
}

.model-name {
    font-size: 1.3em;
    font-weight: bold;
    margin-bottom: 15px;
    color: #667eea;
    display: flex;
    align-items: center;
    justify-content: space-between;
}

.badge {
    background: #667eea;
    color: white;
    padding: 5px 12px;
    border-radius: 20px;
    font-size: 0.8em;
    font-weight: bold;
}

.badge.rank-1 {
    background: #ffd700;
    color: #333;
}

.badge.rank-2 {
    background: #c0c0c0;
    color: #333;
}

.badge.rank-3 {
    background: #cd7f32;
    color: white;
}

.metric-row {
    display: flex;
    justify-content: space-between;
    padding: 10px 0;
    border-bottom: 1px solid #eee;
}

.metric-label {
    font-weight: 500;
    color: #666;
}

.metric-value {
    font-weight: bold;
    font-size: 1.1em;
}

.metric-value.good {
    color: #4caf50;
}

.metric-value.medium {
    color: #ff9800;
}

.metric-value.bad {
    color: #f44336;
}

.campaign-card {
    background: white;
    border-radius: 10px;
    padding: 30px;
    box-shadow: 0 4px 6px rgba(0,0,0,0.1);
    margin-bottom: 30px;
}

.campaign-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding-bottom: 20px;
    border-bottom: 3px solid #667eea;
    margin-bottom: 30px;
}

.campaign-title {
    font-size: 2em;
    font-weight: bold;
}

.campaign-description {
    font-size: 1.1em;
    color: #666;
    margin-top: 5px;
}

.model-comparison {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
    gap: 20px;
}

.comparison-table {
    width: 100%;
    border-collapse: collapse;
    margin-top: 20px;
    background: white;
    border-radius: 8px;
    overflow: hidden;
    box-shadow: 0 2px 4px rgba(0,0,0,0.05);
}

.comparison-table th {
    background: #2196f3;
    color: white;
    padding: 15px;
    text-align: left;
    font-weight: bold;
}

.comparison-table td {
    padding: 12px 15px;
    border-bottom: 1px solid #eee;
}

.comparison-table tr:hover {
    background: #f5f5f5;
}

footer {
    margin-top: 50px;
    padding-top: 30px;
    border-top: 2px solid #eee;
    text-align: center;
    color: #666;
}

@media (max-width: 768px) {
    .container {
        padding: 20px;
    }
    
    header h1 {
        font-size: 1.8em;
    }
    
    .stats-bar {
        grid-template-columns: 1fr;
    }
    
    .model-comparison {
        grid-template-columns: 1fr;
    }
}
</style>'''
    
    # Générer les sections de campagnes
    campaigns_sections = []
    campaign_colors = {
        'beko': '#FF6B6B',
        'nathan': '#4ECDC4',
        'speedy': '#45B7D1',
        'vileda': '#96CEB4',
        'weber': '#FFEAA7'
    }
    
    campaign_descriptions = {
        'beko': 'Électroménager',
        'nathan': 'Jeux éducatifs (multi-documents: facture + code-barres)',
        'speedy': 'Motoculture',
        'vileda': 'Produits ménagers (multi-documents: facture + code-barres)',
        'weber': 'Barbecue'
    }
    
    section_num = 1
    for campaign in ['beko', 'nathan', 'speedy', 'vileda', 'weber']:
        has_data = False
        for model in all_data.keys():
            if campaign in all_data[model]:
                has_data = True
                break
        
        if not has_data:
            continue
        
        section_num += 1
        campaign_html = generate_campaign_section_serie5(
            campaign, all_data, campaign_colors.get(campaign, '#667eea'),
            campaign_descriptions.get(campaign, ''), section_num
        )
        campaigns_sections.append(campaign_html)
    
    # Générer la comparaison globale
    global_comparison = generate_global_comparison(all_data, model_averages)
    
    # Construire le HTML final
    best_model_name = best_model.replace('_', ' ').title() if best_model else 'N/A'
    date = datetime.now().strftime('%d %B %Y à %H:%M')
    num_models = len([m for m in all_data.keys() if all_data[m]])
    
    # Calculer le nombre total de documents (compter une seule fois par campagne, pas par modèle)
    # On utilise le premier modèle disponible pour chaque campagne car tous les modèles évaluent les mêmes documents
    total_docs = 0
    campaigns_seen = set()
    for model_data in all_data.values():
        for campaign, campaign_data in model_data.items():
            if campaign not in campaigns_seen:
                total_docs += campaign_data.get('nombre_documents_total', campaign_data.get('nombre_participations', 0))
                campaigns_seen.add(campaign)
    
    html = f'''<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Rapport d'Évaluation - Série 5 (Multi-Documents)</title>
    {css_style}
</head>
<body>
    <div class="container">
        
    <header>
        <h1>📊 Rapport d'Évaluation Multi-Modèles - Série 5</h1>
        <p>Analyse Comparative des Performances d'Extraction</p>
        <p style="font-size: 0.9em; margin-top: 10px; color: #4ECDC4;">
            ⚡ Évaluation Multi-Documents : Nathan et Vileda incluent facture + code-barres
        </p>
        <p style="font-size: 0.9em; margin-top: 10px;">{total_docs} documents analysés - {total_campaigns} campagnes - {num_models} modèles</p>
    </header>
    
        
    <div class="stats-bar">
        <div class="stat-card">
            <div class="stat-value">{total_docs}</div>
            <div class="stat-label">Documents Analysés</div>
        </div>
        <div class="stat-card">
            <div class="stat-value">{total_campaigns}</div>
            <div class="stat-label">Campagnes</div>
        </div>
        <div class="stat-card">
            <div class="stat-value">{num_models}</div>
            <div class="stat-label">Modèles Comparés</div>
        </div>
        <div class="stat-card">
            <div class="stat-value" style="color: #4caf50;">{best_precision:.1f}%</div>
            <div class="stat-label">Meilleure Précision</div>
            <div style="font-size: 0.8em; margin-top: 5px; color: #666;">{best_model_name}</div>
        </div>
    </div>
    
        
        <div class="content">
            
    <div class="section">
        <h2 class="section-title">
            <span class="section-number">1</span>
            Métriques d'Évaluation
        </h2>
        
        <div class="insight-box" style="border-left-color: #4ECDC4;">
            <div class="insight-title">📋 Évaluation Multi-Documents - Série 5</div>
            <p><strong>Spécificité de cette évaluation :</strong></p>
            <ul style="padding-left: 20px; line-height: 1.8;">
                <li><strong>Nathan et Vileda :</strong> Analyse de <strong>2 types de documents</strong> par participation :
                    <ul style="padding-left: 20px; margin-top: 5px;">
                        <li>Facture d'achat ou ticket de caisse</li>
                        <li>Le code-barres original découpé sur l'emballage du produit acheté</li>
                    </ul>
                </li>
                <li><strong>Autres campagnes :</strong> Analyse de la facture uniquement</li>
                <li><strong>Chaque document est évalué séparément</strong> avec son propre ground truth partiel</li>
            </ul>
        </div>
        
        <div class="insight-box">
            <div class="insight-title">📐 Métriques Calculées</div>
            <p>Notre système d'évaluation mesure les performances d'extraction à travers plusieurs métriques complémentaires :</p>
        </div>
        
        <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 20px; margin-top: 30px;">
            <div class="model-card" style="border-left-color: #2196f3;">
                <div class="model-name" style="color: #2196f3;">Précision Moyenne</div>
                <p><strong>Définition :</strong> Pourcentage moyen de champs extraits correctement par document.</p>
                <p style="margin-top: 10px;"><strong>Calcul :</strong> Pour chaque document, on calcule (nombre de champs corrects / nombre de champs attendus), puis on fait la moyenne sur tous les documents.</p>
                <p style="margin-top: 10px;"><strong>Interprétation :</strong> Mesure la qualité globale de l'extraction. Plus elle est élevée, mieux le modèle extrait les bonnes informations.</p>
                <p style="margin-top: 10px;"><strong>⚠️ Focus :</strong> Nous calculons séparément la précision sur les <strong>champs obligatoires uniquement</strong> pour un score plus pertinent.</p>
            </div>
            
            <div class="model-card" style="border-left-color: #ff9800;">
                <div class="model-name" style="color: #ff9800;">Taux de Complétion</div>
                <p><strong>Définition :</strong> Pourcentage moyen de champs présents (extraits) vs champs attendus.</p>
                <p style="margin-top: 10px;"><strong>Calcul :</strong> Pour chaque document, on calcule (nombre de champs extraits / nombre de champs attendus), puis on fait la moyenne.</p>
                <p style="margin-top: 10px;"><strong>Interprétation :</strong> Mesure la capacité du modèle à tenter d'extraire tous les champs. Un taux élevé avec une précision faible indique que le modèle extrait beaucoup mais se trompe souvent.</p>
            </div>
            
            <div class="model-card" style="border-left-color: #9c27b0;">
                <div class="model-name" style="color: #9c27b0;">Taux d'Exploitabilité</div>
                <p><strong>Définition :</strong> Pourcentage de documents qui passent les contrôles qualité et peuvent être exploités.</p>
                <p style="margin-top: 10px;"><strong>Calcul :</strong> (Nombre de documents exploitables / Nombre total de documents) × 100</p>
                <p style="margin-top: 10px;"><strong>Interprétation :</strong> Mesure l'utilisabilité réelle. Un document non exploitable est rejeté même si quelques champs sont corrects.</p>
            </div>
        </div>
        
        <div class="insight-box warning" style="margin-top: 30px;">
            <div class="insight-title">⚠️ Notes Importantes sur le Calcul des Métriques</div>
            <ul style="padding-left: 20px; line-height: 1.8;">
                <li><strong>Exclusion des champs metadata :</strong> Les champs comme "facture_filename", "code_barre_emballage_filename", etc. sont exclus car ce sont des métadonnées, pas des données à extraire.</li>
                <li><strong>Gestion des valeurs de référence manquantes :</strong> Si un champ (même obligatoire) n'a pas de valeur de référence dans le CSV (ground truth = None), il n'est <strong>pas évalué et ne pénalise pas le modèle</strong>.</li>
                <li><strong>Séparation champs obligatoires/optionnels :</strong> Les champs optionnels (email, téléphone, IBAN) sont évalués séparément. Le <strong>score principal se concentre sur les champs obligatoires</strong>.</li>
                <li><strong>Évaluation par type de document :</strong> Pour Nathan et Vileda, chaque type de document (facture, code-barres) est évalué avec son propre ground truth partiel.</li>
            </ul>
        </div>
    </div>
    
    {''.join(campaigns_sections)}
    
    <div class="section">
        <h2 class="section-title">
            <span class="section-number">{section_num + 1}</span>
            Comparaison Globale des Modèles
        </h2>
        
        {global_comparison}
        
    </div>
    
        </div>
        
        
    <footer>
        <p style="font-size: 1.2em; margin-bottom: 10px;"><strong>Rapport d'Évaluation Multi-Modèles - Série 5 - Projet Takeoff</strong></p>
        <p>Généré le {date}</p>
        <p style="margin-top: 10px; opacity: 0.8;">{total_docs} documents analysés - {total_campaigns} campagnes - {num_models} modèles</p>
        <p style="margin-top: 10px; opacity: 0.8; color: #4ECDC4;">⚡ Évaluation Multi-Documents : Nathan et Vileda incluent facture + code-barres</p>
    </footer>
    
    </div>
</body>
</html>'''
    
    # Encoder toutes les images référencées dans le HTML en base64
    from generate_evaluation_report_new import find_and_encode_images_in_html
    html = find_and_encode_images_in_html(html, base_dir=Path('analysis'))
    
    return html

if __name__ == '__main__':
    import sys
    results_dir = Path('data/results_serie_5/results')
    
    if not results_dir.exists():
        print(f"❌ Dossier introuvable: {results_dir}")
        sys.exit(1)
    
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    output_path = Path(f'rapport_final/rapport_serie_5_{timestamp}.html')
    
    print("=" * 80)
    print("GÉNÉRATION DU RAPPORT HTML - SÉRIE 5")
    print("=" * 80)
    print(f"Résultats: {results_dir}")
    print(f"Sortie: {output_path}")
    print()
    print("📋 Évaluation Multi-Documents : Nathan et Vileda incluent facture + code-barres")
    print()
    
    generate_html_report(results_dir, output_path)
    
    print("\n" + "=" * 80)
    print("✅ RAPPORT GÉNÉRÉ AVEC SUCCÈS")
    print("=" * 80)

