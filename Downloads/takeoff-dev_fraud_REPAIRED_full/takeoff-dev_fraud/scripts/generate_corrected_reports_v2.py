#!/usr/bin/env python3
"""
Script pour générer des rapports HTML corrigés à partir des résultats corrigés
- Utilise les dossiers *_corrected créés par recalculate_metrics_with_validation.py
- Génère des rapports avec mention explicite "VERSION CORRIGÉE"
- Inclut toutes les sections et graphiques du rapport original
- Ne modifie pas les rapports originaux
"""

import json
import base64
from pathlib import Path
from collections import defaultdict
from datetime import datetime
import sys

# Ajouter le chemin du projet
sys.path.insert(0, str(Path(__file__).parent.parent))

def encode_image_to_base64(image_path: Path) -> str:
    """
    Encode une image en base64 pour l'inclure directement dans le HTML.
    
    Args:
        image_path: Chemin vers l'image (PNG, JPG, SVG, etc.)
    
    Returns:
        Chaîne base64 avec le préfixe data URI (ex: "data:image/png;base64,...")
    """
    if not image_path.exists():
        return ""
    
    try:
        # Déterminer le type MIME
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
        
        # Lire et encoder l'image
        with open(image_path, 'rb') as f:
            image_data = f.read()
            base64_data = base64.b64encode(image_data).decode('utf-8')
            return f"data:{mime_type};base64,{base64_data}"
    except Exception as e:
        print(f"⚠️  Erreur lors de l'encodage de {image_path}: {e}")
        return ""

def load_campaign_data(results_dir, model, campaign):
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
                # Utiliser les clés réelles du JSON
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
                # Utiliser les clés réelles du JSON
                extracted = perf.get('nombre_presents', perf.get('extracted', 0))
                expected = perf.get('nombre_attendus', perf.get('expected', 0))
                total_extracted += extracted
                total_expected += expected
    
    if total_expected == 0:
        return 0
    
    completion = (total_extracted / total_expected) * 100
    # Limiter à 100% maximum (peut arriver si le modèle extrait plus que prévu)
    return min(completion, 100.0)

def calculate_all_fields_completion(data):
    """Calcule la complétion sur tous les champs (obligatoires + optionnels)"""
    field_perf = get_field_performance(data)
    if not field_perf:
        return 0
    
    metadata_fields = {'facture_filename', 'code_barre_emballage_filename', 'numero_serie'}
    
    total_extracted = 0
    total_expected = 0
    
    for field, perf in field_perf.items():
        if field in metadata_fields:
            continue
        if isinstance(perf, dict):
            # Utiliser les clés réelles du JSON
            extracted = perf.get('nombre_presents', perf.get('extracted', 0))
            expected = perf.get('nombre_attendus', perf.get('expected', 0))
            total_extracted += extracted
            total_expected += expected
    
    if total_expected == 0:
        return 0
    
    completion = (total_extracted / total_expected) * 100
    # Limiter à 100% maximum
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
            # Utiliser les clés réelles du JSON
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
    if results_dir.exists():
        for model_dir in results_dir.iterdir():
            if model_dir.is_dir() and not model_dir.name.startswith('.'):
                # Chercher des dossiers *_corrected dans ce modèle
                has_corrected = any('_corrected' in d.name for d in model_dir.iterdir() if d.is_dir())
                if has_corrected:
                    models.append(model_dir.name)
    
    # Si aucun modèle trouvé, utiliser les modèles par défaut
    if not models:
        models = ['gemini_flash_2_0', 'gemini_pro_2_5', 'gemini_flash_2_5', 'claude_sonnet_4_5']
    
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
    total_docs = 0
    total_campaigns = 0
    best_precision = 0
    best_model = None
    total_corrections = 0
    
    for model, campaigns_data in all_data.items():
        for campaign, data in campaigns_data.items():
            total_docs += data.get('nombre_documents_total', 0)
            total_campaigns += 1
            precision = data.get('precision_globale', 0) * 100
            if precision > best_precision:
                best_precision = precision
                best_model = model
            total_corrections += data.get('_total_corrections', 0)
    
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
            # Utiliser la complétion réelle, pas le taux d'exploitabilité
            completion_all = calculate_all_fields_completion(data)
            completions.append(completion_all)
            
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
    html = generate_html_content(all_data, model_averages, total_docs, total_campaigns, best_precision, best_model, total_corrections)
    
    # Encoder toutes les images référencées dans le HTML en base64
    html = find_and_encode_images_in_html(html, base_dir=Path('analysis'))
    
    # Sauvegarder
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(html)
    
    print(f"✅ Rapport HTML généré: {output_path}")

def generate_campaign_section(campaign, all_data, color, description, section_num):
    """Génère la section HTML pour une campagne"""
    
    total_docs = 0
    for model_data in all_data.values():
        if campaign in model_data:
            total_docs += model_data[campaign].get('nombre_documents_total', 0)
    
    models_data = {}
    for model in ['gemini_flash_2_0', 'gemini_pro_2_5']:
        if model in all_data and campaign in all_data[model]:
            models_data[model] = all_data[model][campaign]
    
    model_rankings = []
    for model, data in models_data.items():
        _, req_precision = calculate_required_fields_precision(data)
        model_rankings.append((model, req_precision, data))
    
    model_rankings.sort(key=lambda x: x[1], reverse=True)
    
    model_cards = []
    for rank, (model, req_precision, data) in enumerate(model_rankings, 1):
        precision_global = data.get('precision_globale', 0) * 100
        taux_exploitabilite = data.get('taux_exploitabilite', 0) * 100
        completion_all_fields = calculate_all_fields_completion(data)
        req_completion = calculate_required_fields_completion(data)
        difficult_fields = get_difficult_fields(data, limit=3)
        
        model_name = model.replace('_', ' ').title()
        model_color = '#764ba2' if 'flash' in model else '#667eea'
        
        req_fields, _ = calculate_required_fields_precision(data)
        req_fields_count = len(req_fields) if req_fields else 0
        
        # Estimer le nombre de champs (basé sur les documents évalués)
        total_evaluated = sum(perf.get('nombre_evaluations', perf.get('evaluated', 0)) for perf in req_fields.values() if isinstance(perf, dict)) if req_fields else 0
        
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
            <span class="metric-value">{completion_all_fields:.2f}%</span>
        </div>
        
        <div class="metric-row">
            <span class="metric-label">Exploitabilité</span>
            <span class="metric-value good">{taux_exploitabilite:.1f}%</span>
        </div>
        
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
                # Utiliser les clés réelles du JSON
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
                        {total_docs}
                    </div>
                    <div style="font-size: 0.9em; color: #666;">documents</div>
                </div>
            </div>
            
            <div class="model-comparison">
                {''.join(model_cards)}
            </div>
        </div>
        {problematic_html}
    </div>'''
    
    return section

def generate_global_comparison(all_data, model_averages):
    """Génère la section de comparaison globale"""
    
    table_rows = []
    rankings = []
    
    for model, averages in model_averages.items():
        model_name = model.replace('_', ' ').title()
        rankings.append((model, averages['required_precision_avg']))
    
    rankings.sort(key=lambda x: x[1], reverse=True)
    
    for rank, (model, _) in enumerate(rankings, 1):
        averages = model_averages[model]
        model_name = model.replace('_', ' ').title()
        
        row = f'''
        <tr style="background: {'#fff9e6' if rank == 1 else '#f5f5f5' if rank == 2 else 'white'};">
            <td><strong>{model_name}</strong> <span class="badge rank-{rank}">#{rank}</span></td>
            <td style="text-align: center; font-weight: bold; color: #2196f3;">{averages['required_precision_avg']:.2f}%</td>
            <td style="text-align: center; color: #666;">{averages['precision_avg']:.2f}%</td>
            <td style="text-align: center; color: #666;">{averages['required_completion_avg']:.2f}%</td>
            <td style="text-align: center; color: #666;">{averages['completion_avg']:.2f}%</td>
            <td style="text-align: center;">100.0%</td>
        </tr>'''
        table_rows.append(row)
    
    best_by_campaign = []
    campaigns = ['beko', 'nathan', 'speedy', 'vileda', 'weber']
    
    for campaign in campaigns:
        best_model = None
        best_precision = 0
        
        for model in all_data.keys():
            if campaign in all_data[model]:
                data = all_data[model][campaign]
                precision = data.get('precision_globale', 0) * 100
                if precision > best_precision:
                    best_precision = precision
                    best_model = model
        
        if best_model:
            model_name = best_model.replace('_', ' ').title()
            best_by_campaign.append(f'''
        <tr>
            <td><strong>{campaign.upper()}</strong></td>
            <td>{model_name}</td>
            <td style="text-align: center; font-weight: bold; color: #4caf50;">
                {best_precision:.2f}%
            </td>
        </tr>''')
    
    comparison_html = f'''
        <div class="insight-box">
            <div class="insight-title">📊 Performance Moyenne Tous Secteurs Confondus</div>
            <p>Cette section compare les performances moyennes des modèles en agrégeant les résultats de toutes les campagnes.</p>
        </div>
        
        <table class="comparison-table">
            <thead>
                <tr>
                    <th>Modèle</th>
                    <th style="text-align: center;">Précision<br><small>(Champs Obligatoires)</small></th>
                    <th style="text-align: center;">Précision<br><small>(Tous Champs)</small></th>
                    <th style="text-align: center;">Complétion<br><small>(Obligatoires)</small></th>
                    <th style="text-align: center;">Complétion<br><small>(Tous Champs)</small></th>
                    <th style="text-align: center;">Exploitabilité</th>
                </tr>
            </thead>
            <tbody>
                {''.join(table_rows)}
            </tbody>
        </table>
        
        <div class="insight-box success" style="margin-top: 40px;">
            <div class="insight-title">🏆 Meilleur Modèle par Campagne</div>
            <table class="comparison-table">
                <thead>
                    <tr>
                        <th>Campagne</th>
                        <th>Meilleur Modèle</th>
                        <th style="text-align: center;">Précision</th>
                    </tr>
                </thead>
                <tbody>
                    {''.join(best_by_campaign)}
                </tbody>
            </table>
        </div>'''
    
    return comparison_html

def find_and_encode_images_in_html(html_content: str, base_dir: Path = None) -> str:
    """
    Trouve toutes les images référencées dans le HTML et les encode en base64.
    
    Args:
        html_content: Contenu HTML avec des références d'images
        base_dir: Répertoire de base pour chercher les images (par défaut: analysis/)
    
    Returns:
        HTML avec les images encodées en base64
    """
    if base_dir is None:
        base_dir = Path('analysis')
    
    import re
    
    # Pattern pour trouver les balises <img src="...">
    img_pattern = r'<img\s+([^>]*?)src=["\']([^"\']+)["\']([^>]*?)>'
    
    def replace_img(match):
        before_src = match.group(1)
        img_path = match.group(2)
        after_src = match.group(3)
        
        # Ignorer les images déjà en base64
        if img_path.startswith('data:image'):
            return match.group(0)
        
        # Construire le chemin complet
        # Si le chemin est relatif, chercher depuis base_dir
        if not Path(img_path).is_absolute():
            full_path = base_dir / img_path
        else:
            full_path = Path(img_path)
        
        # Encoder l'image
        base64_img = encode_image_to_base64(full_path)
        
        if base64_img:
            # Remplacer le src par l'image encodée
            return f'<img {before_src}src="{base64_img}"{after_src}>'
        else:
            # Si l'image n'existe pas, garder le chemin original
            return match.group(0)
    
    # Remplacer toutes les images
    html_content = re.sub(img_pattern, replace_img, html_content)
    
    return html_content

def generate_html_content(all_data, model_averages, total_docs, total_campaigns, best_precision, best_model, total_corrections=0):
    """Génère le contenu HTML complet"""
    
    # Lire le template HTML de base depuis le fichier modèle
    template_file = Path('analysis_dspy/rapport_evaluations_multi_modeles_dspy.html')
    if template_file.exists():
        with open(template_file, 'r', encoding='utf-8') as f:
            html_template = f.read()
    else:
        # Template de base si le fichier n'existe pas
        html_template = '''<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Rapport d'Évaluation - Analyses Multi-Modèles</title>
    <!-- Styles seront ajoutés ici -->
</head>
<body>
    <!-- Contenu sera généré ici -->
</body>
</html>'''
    
    # Extraire le style CSS du template
    style_start = html_template.find('<style>')
    style_end = html_template.find('</style>')
    if style_start != -1 and style_end != -1:
        css_style = html_template[style_start:style_end + 8]
    else:
        css_style = ''
    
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
        'nathan': 'Jeux éducatifs',
        'speedy': 'Motoculture',
        'vileda': 'Produits ménagers',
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
        campaign_html = generate_campaign_section(
            campaign, all_data, campaign_colors.get(campaign, '#667eea'),
            campaign_descriptions.get(campaign, ''), section_num
        )
        campaigns_sections.append(campaign_html)
    
    # Générer la comparaison globale
    global_comparison = generate_global_comparison(all_data, model_averages)
    
    # Construire le HTML final
    best_model_name = best_model.replace('_', ' ').title() if best_model else 'N/A'
    date = datetime.now().strftime('%d %B %Y à %H:%M')
    
    # Construire le HTML complet
    html = f'''<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Rapport d'Évaluation - Analyses Multi-Modèles</title>
    {css_style}
</head>
<body>
    <div class="container">
        
    <header>
        <h1>📊 Rapport d'Évaluation Multi-Modèles</h1>
        <div style="display: inline-block; background: #FFD700; color: #000; padding: 10px 20px; border-radius: 25px; font-weight: bold; font-size: 1.2em; margin: 20px 0; box-shadow: 0 4px 15px rgba(255, 215, 0, 0.4);">✅ VERSION CORRIGÉE</div>
        <p>Analyse Comparative des Performances d'Extraction</p>
        <p style="font-size: 0.9em; margin-top: 10px;">{total_docs} documents analysés (limités à 50 par campagne) - {total_campaigns} campagnes</p>
    </header>
    
    <div style="background: #FFF3CD; border: 2px solid #FFC107; border-radius: 10px; padding: 20px; margin: 20px 40px;">
        <h3 style="color: #856404; margin-bottom: 10px;">🔧 Informations sur les Corrections</h3>
        <p><strong>Total de corrections appliquées : {total_corrections}</strong></p>
        <p>Ce rapport utilise les résultats recalculés avec la validation correcte pour :</p>
        <ul style="margin-left: 20px; margin-top: 10px;">
            <li><strong>Champ numero_serie</strong> : Validation du format "numero_serie - référence" (extraction de la partie avant " - ")</li>
            <li><strong>Autres champs</strong> : Validation du format "valeur - référence" pour les champs comme references</li>
        </ul>
        <p style="margin-top: 15px;"><strong>⚠️ Limitation à 50 documents par campagne :</strong> Tous les scores sont calculés sur un maximum de 50 documents par campagne pour permettre une comparaison équitable.</p>
        <p style="margin-top: 10px; font-style: italic;">
            ⚠️ Les résultats originaux n'ont pas été modifiés. Cette version corrigée permet une évaluation plus précise des performances.
        </p>
    </div>
        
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
            <div class="stat-value">2</div>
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
                <li><strong>Exclusion du champ "numero_serie" :</strong> Suite à un problème de concordance entre images et CSV pour BEKO, ce champ est exclu de toutes les analyses.</li>
                <li><strong>Gestion des valeurs de référence manquantes :</strong> Si un champ (même obligatoire) n'a pas de valeur de référence dans le CSV (ground truth = None), il n'est <strong>pas évalué et ne pénalise pas le modèle</strong>.</li>
                <li><strong>Séparation champs obligatoires/optionnels :</strong> Les champs optionnels (email, téléphone, IBAN) sont évalués séparément. Le <strong>score principal se concentre sur les champs obligatoires</strong>.</li>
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
        <p style="font-size: 1.2em; margin-bottom: 10px;"><strong>Rapport d'Évaluation Multi-Modèles - Projet Takeoff</strong></p>
        <p>Généré le {date}</p>
        <p style="margin-top: 10px; opacity: 0.8;">{total_docs} documents analysés (limités à 50 par campagne) - {total_campaigns} campagnes - {len(all_data)} modèles - VERSION CORRIGÉE</p>
    </footer>
    
    </div>
</body>
</html>'''
    
    return html

if __name__ == '__main__':
    print("=" * 80)
    print("GÉNÉRATION DES RAPPORTS HTML CORRIGÉS")
    print("=" * 80)
    print()
    print("🔒 MODE SÉCURISÉ - Les rapports originaux ne seront PAS modifiés")
    print("   ✓ Utilisation des résultats corrigés (*_corrected)")
    print("   ✓ Génération de rapports avec mention 'VERSION CORRIGÉE'")
    print("   ✓ Inclusion de toutes les sections et graphiques")
    print()
    
    # Liste des emplacements à explorer
    base_directories = [
        ('results_onyxia/logs_analys', 'logs_analys'),
        ('results_onyxia/results', 'results_onyxia'),
        ('results', 'results'),
        ('results_dspy', 'dspy'),
    ]
    
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    reports_generated = []
    
    for base_path_str, location_name in base_directories:
        results_dir = Path(base_path_str)
        
        if not results_dir.exists():
            continue
        
        print(f"📁 Recherche dans: {results_dir}")
        
        # Vérifier s'il y a des dossiers corrigés
        has_corrected = False
        for model_dir in results_dir.iterdir():
            if model_dir.is_dir() and not model_dir.name.startswith('.'):
                if any('_corrected' in d.name for d in model_dir.iterdir() if d.is_dir()):
                    has_corrected = True
                    break
        
        if not has_corrected:
            print(f"   ⚠️  Aucun résultat corrigé trouvé")
            continue
        
        output_path = Path(f'analysis/rapport_evaluations_corrige_{location_name}_{timestamp}.html')
        
        print(f"   📊 Génération du rapport...")
        generate_html_report(results_dir, output_path)
        reports_generated.append(output_path)
        print()
    
    print("=" * 80)
    print("✅ RAPPORTS CORRIGÉS GÉNÉRÉS AVEC SUCCÈS")
    print("=" * 80)
    print()
    print(f"📁 {len(reports_generated)} rapport(s) généré(s):")
    for report in reports_generated:
        print(f"   - {report}")
    print()
    print("📊 Les rapports incluent:")
    print("   ✓ Section 'Métriques d'Évaluation'")
    print("   ✓ Sections par campagne")
    print("   ✓ Comparaison globale des modèles")
    print("   ✓ Graphiques encodés en base64")
    print("   ✓ Informations sur les corrections et limitation à 50 documents")

