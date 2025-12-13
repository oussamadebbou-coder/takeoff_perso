#!/usr/bin/env python3
"""
Script pour générer un rapport HTML d'évaluation avec graphiques
à partir des résultats dans les dossiers se terminant par "_max40"
Utilise la même logique que generate_corrected_reports_v2.py
"""

import json
import base64
import sys
from pathlib import Path
from collections import defaultdict
from datetime import datetime
from typing import Dict

# Ajouter le répertoire racine au path
PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# Importer les fonctions nécessaires depuis generate_corrected_reports_v2
from scripts.generate_corrected_reports_v2 import (
    encode_image_to_base64,
    calculate_required_fields_precision,
    calculate_required_fields_completion,
    get_difficult_fields,
    find_and_encode_images_in_html
)


def load_campaign_data_max40(results_dir: Path, model: str, campaign: str):
    """Charge les données d'une campagne depuis un dossier _max40"""
    model_dir = results_dir / model
    if not model_dir.exists():
        return None
    
    # Cas spécial pour Speedy : utiliser speedy_multi_docs_max40 (sans timestamp)
    if campaign.lower() == 'speedy':
        speedy_dir = model_dir / 'speedy_multi_docs_max40'
        if speedy_dir.exists() and speedy_dir.is_dir():
            campaign_dirs = [speedy_dir]
        else:
            campaign_dirs = []
    else:
        campaign_dirs = []
    
    # Chercher les dossiers se terminant par _max40 et contenant 944 (derniers résultats)
    if not campaign_dirs:
        for campaign_dir in model_dir.iterdir():
            if not campaign_dir.is_dir():
                continue
            
            # Filtrer uniquement les résultats 944_max40
            if campaign_dir.name.endswith('_max40') and campaign in campaign_dir.name and '944' in campaign_dir.name:
                campaign_dirs.append(campaign_dir)
    
    # Si aucun résultat 944 trouvé, chercher tous les _max40 (fallback)
    if not campaign_dirs:
        for campaign_dir in model_dir.iterdir():
            if not campaign_dir.is_dir():
                continue
            if campaign_dir.name.endswith('_max40') and campaign in campaign_dir.name:
                campaign_dirs.append(campaign_dir)
    
    # Trier par nom pour obtenir le plus récent (timestamp dans le nom)
    if campaign_dirs:
        campaign_dirs.sort(key=lambda x: x.name, reverse=True)
        campaign_dir = campaign_dirs[0]
        summary_file = campaign_dir / 'campaign_summary.json'
        detailed_file = campaign_dir / 'detailed_results.jsonl'
        
        if summary_file.exists():
            try:
                with open(summary_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                
                # Ajouter le comptage des documents nécessitant une correction humaine
                if detailed_file.exists():
                    human_review_count = 0
                    try:
                        with open(detailed_file, 'r', encoding='utf-8') as f:
                            for line in f:
                                if line.strip():
                                    doc = json.loads(line)
                                    champs_evalues = doc.get('champs_evalues', {}) or {}
                                    for field_eval in champs_evalues.values():
                                        if isinstance(field_eval, dict) and field_eval.get('needs_human_review', False):
                                            human_review_count += 1
                                            break
                    except Exception:
                        pass  # Si erreur, on continue sans ce comptage
                    
                    data['nombre_documents_review_humaine'] = human_review_count
                
                return data
            except Exception as e:
                print(f"  ⚠️  Erreur lecture {summary_file}: {e}")
    
    return None

def calculate_performance_by_document_type(data: Dict, campaign_name: str = None) -> Dict[str, Dict]:
    """
    Retourne les performances par type de document depuis campaign_summary.json.
    Fait confiance aux valeurs déjà calculées et sauvegardées.
    Ne recalcule que si les valeurs sont vraiment absentes.
    """
    performance_par_type = data.get('performance_par_type', {})
    
    # Si performance_par_type existe et contient des valeurs, les utiliser directement
    # Ne recalculer QUE si performance_par_type est complètement vide
    if performance_par_type:
        # Vérifier si toutes les valeurs sont valides (au moins un type a des métriques)
        has_valid_data = False
        for perf in performance_par_type.values():
            nb_docs = perf.get('nombre_documents', 0)
            precision = perf.get('precision_moyenne', 0)
            completion = perf.get('taux_completion', 0)
            # Si au moins un type a des documents ET (précision > 0 OU complétion > 0), les données sont valides
            if nb_docs > 0 and (precision > 0 or completion > 0):
                has_valid_data = True
                break
        
        # Si les données sont valides, les utiliser directement
        if has_valid_data:
            # Seulement calculer le taux_exploitabilite s'il manque
            needs_exploitability_calc = False
            for doc_type, perf in performance_par_type.items():
                if 'taux_exploitabilite' not in perf or perf.get('taux_exploitabilite') is None:
                    needs_exploitability_calc = True
                    break
            
            if needs_exploitability_calc:
                # Calculer seulement le taux_exploitabilite depuis detailed_results.jsonl
                _calculate_missing_exploitability(performance_par_type, campaign_name, data)
            
            return performance_par_type
    
    # Si performance_par_type est vide, on ne peut rien faire
    # Les valeurs doivent être calculées par les scripts de recalcul, pas par le rapport
    return {}


def _calculate_missing_exploitability(performance_par_type: Dict, campaign_name: str, data: Dict) -> None:
    """
    Calcule seulement le taux_exploitabilite manquant depuis detailed_results.jsonl.
    Ne modifie pas les autres métriques (précision, complétion) qui sont déjà correctes.
    """
    from pathlib import Path
    from collections import defaultdict
    import json
    
    results_dir = Path('new_process/results/results/gemini_pro_2_5')
    if not campaign_name:
        campaign_name = data.get('nom_campagne', '').lower() or data.get('campagne_id', '').lower()
    
    campaign_dirs = []
    if campaign_name:
        if campaign_name.lower() == 'speedy':
            speedy_dir = results_dir / 'speedy_multi_docs_max40'
            if speedy_dir.exists() and speedy_dir.is_dir():
                campaign_dirs = [speedy_dir]
        else:
            for campaign_dir in results_dir.iterdir():
                if not campaign_dir.is_dir():
                    continue
                if campaign_dir.name.endswith('_max40') and campaign_name in campaign_dir.name and '944' in campaign_dir.name:
                    campaign_dirs.append(campaign_dir)
            if not campaign_dirs:
                for campaign_dir in results_dir.iterdir():
                    if not campaign_dir.is_dir():
                        continue
                    if campaign_dir.name.endswith('_max40') and campaign_name in campaign_dir.name:
                        campaign_dirs.append(campaign_dir)
    
    if campaign_dirs:
        campaign_dirs.sort(key=lambda x: x.name, reverse=True)
        campaign_dir = campaign_dirs[0]
        detailed_file = campaign_dir / 'detailed_results.jsonl'
        
        if detailed_file.exists():
            docs_by_type = defaultdict(list)
            with open(detailed_file, 'r', encoding='utf-8') as f:
                for line in f:
                    if line.strip():
                        try:
                            doc = json.loads(line)
                            doc_type = doc.get('type_document', 'unknown')
                            precision_doc = doc.get('precision_document')
                            if precision_doc is not None:
                                docs_by_type[doc_type].append(precision_doc)
                        except json.JSONDecodeError:
                            continue
            
            # Calculer le taux d'exploitabilité pour chaque type manquant
            for doc_type, precisions in docs_by_type.items():
                if doc_type in performance_par_type:
                    perf = performance_par_type[doc_type]
                    if 'taux_exploitabilite' not in perf or perf.get('taux_exploitabilite') is None:
                        # Utiliser les précisions disponibles
                        docs_exploitables = sum(1 for p in precisions if p >= 0.8)
                        taux_exploitabilite = docs_exploitables / len(precisions) if len(precisions) > 0 else 0.0
                        perf['taux_exploitabilite'] = round(taux_exploitabilite, 4)
                        perf['nombre_exploitables'] = docs_exploitables

def _generate_human_review_section(data: Dict) -> str:
    """Génère la section HTML pour les documents nécessitant une review humaine"""
    human_review_count = data.get("nombre_documents_review_humaine", 0)
    # Toujours afficher, même si 0, pour indiquer que le comptage est fait
    return f'''
        <div class="metric-row" style="margin-top: 10px; padding-top: 10px; border-top: 1px solid #eee;">
            <span class="metric-label" style="color: {'#ff9800' if human_review_count > 0 else '#999'};">
                {'⚠️' if human_review_count > 0 else '✓'} Review Humaine Requise
            </span>
            <span class="metric-value" style="color: {'#ff9800' if human_review_count > 0 else '#999'};">
                {human_review_count} document{'s' if human_review_count != 1 else ''}
            </span>
        </div>
        '''

def generate_campaign_section_max40(campaign, all_data, color, description, section_num):
    """Génère la section HTML pour une campagne - adapté pour _max40 avec performances par type de document"""
    from scripts.generate_corrected_reports_v2 import (
        calculate_required_fields_precision,
        calculate_required_fields_completion,
        get_difficult_fields,
        get_field_performance
    )
    
    total_docs = 0
    for model_data in all_data.values():
        if campaign in model_data:
            # Utiliser nombre_participations en priorité (nombre réel de participations évaluées)
            # nombre_documents_total compte tous les documents (facture + code_barres, etc.)
            # nombre_participations compte le nombre réel de participations uniques
            total_docs += model_data[campaign].get('nombre_participations',
                                                   model_data[campaign].get('nombre_documents_total',
                                                                          model_data[campaign].get('nombre_documents', 0)))
    
    models_data = {}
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
        precision_global = data.get('precision_globale', 0) * 100
        taux_exploitabilite = data.get('taux_exploitabilite', 0) * 100
        
        # Calculer les performances par type de document
        performance_par_type = calculate_performance_by_document_type(data, campaign.lower())
        
        # Calculer la complétion moyenne depuis performance_par_type si disponible
        # Sinon, utiliser calculate_required_fields_completion comme fallback
        if performance_par_type:
            completions = []
            total_docs = 0
            for perf_type in performance_par_type.values():
                completion_type = perf_type.get('taux_completion', 0)
                nb_docs = perf_type.get('nombre_documents', 0)
                if isinstance(completion_type, float) and completion_type <= 1.0:
                    completion_type = completion_type * 100
                if nb_docs > 0:
                    completions.append(completion_type)
                    total_docs += nb_docs
            if completions:
                # Moyenne pondérée par le nombre de documents
                req_completion = sum(completions) / len(completions)
            else:
                req_completion = calculate_required_fields_completion(data)
        else:
            req_completion = calculate_required_fields_completion(data)
        
        difficult_fields = get_difficult_fields(data, limit=3)
        
        model_name = model.replace('_', ' ').title()
        model_color = '#764ba2' if 'flash' in model else '#667eea'
        
        # Générer le HTML pour les performances par type de document
        type_docs_html = ''
        if performance_par_type:
            type_docs_html = '<div style="margin-top: 15px; padding: 12px; background: #f9f9f9; border-radius: 8px; border-left: 3px solid #4ECDC4;">'
            type_docs_html += '<div style="font-size: 0.9em; font-weight: bold; color: #4ECDC4; margin-bottom: 8px;">📄 Performances par Type de Document</div>'
            for doc_type, perf_type in performance_par_type.items():
                type_name = doc_type.replace('_', ' ').title()
                nb_docs = perf_type.get('nombre_documents', perf_type.get('total_documents', 0))
                precision_type = perf_type.get('precision_moyenne', perf_type.get('precision', 0))
                if isinstance(precision_type, float) and precision_type <= 1.0:
                    precision_type = precision_type * 100
                completion_type = perf_type.get('taux_completion', perf_type.get('completion_moyenne', 0))
                if isinstance(completion_type, float) and completion_type <= 1.0:
                    completion_type = completion_type * 100
                
                # Calculer le taux d'exploitabilité pour ce type
                taux_exploitabilite_type = perf_type.get('taux_exploitabilite', 0)
                if isinstance(taux_exploitabilite_type, float) and taux_exploitabilite_type <= 1.0:
                    taux_exploitabilite_type = taux_exploitabilite_type * 100
                nombre_exploitables = perf_type.get('nombre_exploitables', 0)
                
                type_docs_html += f'''
                <div style="margin-top: 8px; padding: 8px; background: white; border-radius: 5px;">
                    <strong>{type_name}:</strong> {nb_docs} documents | 
                    Précision: <span style="color: {'#4caf50' if precision_type >= 30 else '#ff9800' if precision_type >= 15 else '#f44336'}">{precision_type:.1f}%</span> | 
                    Complétion: <span style="color: {'#4caf50' if completion_type >= 70 else '#ff9800' if completion_type >= 50 else '#f44336'}">{completion_type:.1f}%</span> | 
                    Exploitabilité: <span style="color: {'#4caf50' if taux_exploitabilite_type >= 50 else '#ff9800' if taux_exploitabilite_type >= 25 else '#f44336'}">{taux_exploitabilite_type:.1f}%</span> ({nombre_exploitables}/{nb_docs})
                </div>'''
            type_docs_html += '''
            <div style="margin-top: 12px; padding: 10px; background: #fff3cd; border-radius: 5px; border-left: 3px solid #ff9800;">
                <div style="font-size: 0.85em; font-weight: bold; color: #856404; margin-bottom: 6px;">ℹ️ Explication du Taux d'Exploitabilité</div>
                <div style="font-size: 0.75em; color: #856404; line-height: 1.6;">
                    <strong>Définition :</strong> Le taux d'exploitabilité indique le pourcentage de documents d'un type donné qui <strong>ne nécessitent pas de post-traitement</strong> après extraction.<br>
                    <strong>Critère :</strong> Un document est considéré comme exploitable si sa précision est >= 80%. En dessous de ce seuil, le document nécessite des corrections manuelles (post-traitement) avant d'être utilisable.<br>
                    <strong>Exemple concret :</strong> Si vous voyez "Exploitabilité: 65.0% (13/20)", cela signifie que sur 20 documents de ce type, <strong>13 peuvent être utilisés directement sans post-traitement</strong>, tandis que <strong>7 nécessitent un post-traitement</strong> (corrections manuelles).
                </div>
            </div>'''
            type_docs_html += '</div>'
        
        card = f'''
    <div class="model-card" style="border-left-color: {model_color};">
        <div class="model-name" style="color: {model_color};">
            {model_name}
            <span class="badge rank-{rank}">#{rank}</span>
        </div>
        
        <div style="font-size: 0.85em; color: #999; margin-bottom: 8px;">📊 Métriques Globales</div>
        
        <div class="metric-row">
            <span class="metric-label">Précision Moyenne</span>
            <span class="metric-value">{precision_global:.2f}%</span>
        </div>
        
        <div class="metric-row">
            <span class="metric-label">Complétion Moyenne</span>
            <span class="metric-value">{req_completion:.2f}%</span>
        </div>
        
        
        {_generate_human_review_section(data)}
        
        {type_docs_html}
        
        {f'<div style="margin-top: 15px; font-size: 0.85em; color: #666;"><strong>Champs difficiles:</strong><br><span style="font-size: 0.9em;">{", ".join(difficult_fields[:3])}</span></div>' if difficult_fields else ''}
    </div>'''
        model_cards.append(card)
    
    # Note spéciale pour Nathan concernant les champs d'adresse
    nathan_note = ''
    if campaign.lower() == 'nathan':
        nathan_note = '''
        <div style="margin: 15px 0; padding: 12px; background: #fff3cd; border-left: 4px solid #ffc107; border-radius: 5px;">
            <div style="font-weight: bold; color: #856404; margin-bottom: 5px;">⚠️ Note importante - Champs d'adresse exclus</div>
            <div style="font-size: 0.9em; color: #856404; line-height: 1.5;">
                Les champs d'adresse (<code>adresse</code>, <code>code_postal</code>, <code>ville</code>, <code>pays</code>) 
                ont été exclus de l'évaluation pour la campagne Nathan car ils ne sont <strong>pas toujours présents</strong> 
                sur les tickets de caisse. Les coordonnées dans le CSV peuvent provenir d'autres sources (formulaire 
                d'inscription en ligne, etc.) et ne sont pas forcément visibles sur le document physique.
                <br><br>
                <strong>Note:</strong> Le champ <code>pays</code> peut être déduit de l'adresse si celle-ci est présente, 
                mais comme l'adresse n'est pas toujours visible sur les tickets, le pays ne peut pas être extrait de manière 
                fiable depuis les documents.
            </div>
        </div>
        '''
    
    section = f'''
    <div class="section">
        <h2 class="section-title">
            <span class="section-number">{section_num}</span>
            Campagne {campaign.upper()}
        </h2>
        
        {nathan_note}
        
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
                    <div style="font-size: 0.9em; color: #666;">participations</div>
                </div>
            </div>
            
            <div class="model-comparison">
                {''.join(model_cards)}
            </div>
        </div>
        
        {generate_document_type_charts_only(campaign, models_data)}
    </div>'''
    
    return section

def get_campaign_excluded_fields(campaign: str) -> set:
    """Retourne les champs à exclure pour une campagne donnée"""
    from src.common.campaign_config import CSV_TO_SCHEMA_MAPPING
    
    # Champs utilisés par campagne (basés sur le mapping CSV)
    campaign_fields = set()
    if campaign in CSV_TO_SCHEMA_MAPPING:
        campaign_fields = set(CSV_TO_SCHEMA_MAPPING[campaign].values())
    
    # Champs toujours exclus (métadonnées)
    always_excluded = {
        'facture_filename',
        'code_barre_emballage_filename',
        'preuve_montage_filename',
        'photo_profil_filename',
    }
    
    # Champs généralement exclus (sauf exceptions)
    generally_excluded = {
        'email',  # N'apparaît pas dans les documents
        'date_naissance',  # N'apparaît pas dans les documents (sauf carte grise Speedy)
        'telephone',  # N'apparaît pas dans les documents
        'iban',  # N'apparaît pas dans les documents
    }
    
    # Exceptions par campagne
    if campaign == 'speedy':
        # date_naissance est extraite depuis carte grise pour Speedy
        generally_excluded = {f for f in generally_excluded if f != 'date_naissance'}
    
    # Champs spécifiques à exclure par campagne
    campaign_specific_excluded = set()
    
    if campaign == 'beko':
        # Beko n'utilise pas gencode (pas de code-barres, seulement facture et numéro de série)
        campaign_specific_excluded.add('gencode')
        # Beko n'utilise pas montant_total (colonne CSV contient que des 0)
        campaign_specific_excluded.add('montant_total')
    
    if campaign == 'vileda':
        # Vileda : exclusion des champs d'adresse et nom/prenom (trop peu présents sur tickets de caisse)
        campaign_specific_excluded.update([
            'adresse',
            'complement_adresse',
            'code_postal',
            'ville',
            'pays',
            'nom',
            'prenom'
        ])
    
    if campaign == 'nathan':
        # Nathan : exclusion des champs d'adresse (pas toujours présents sur documents)
        campaign_specific_excluded.update([
            'adresse',
            'complement_adresse',
            'code_postal',
            'ville',
            'pays'
        ])
    
    # Combiner tous les exclus
    excluded = always_excluded | generally_excluded | campaign_specific_excluded
    
    # Retourner les champs qui ne sont PAS dans la liste des champs utilisés OU qui sont explicitement exclus
    # Mais on veut exclure ceux qui sont dans excluded ET qui ne sont pas dans campaign_fields
    # En fait, on veut exclure les champs qui sont dans excluded
    return excluded

def generate_campaign_charts(campaign: str, models_data: Dict) -> str:
    """Génère les graphiques pour une campagne (précision par champ et précision vs extraction)"""
    import matplotlib
    matplotlib.use('Agg')  # Backend non-interactif
    import matplotlib.pyplot as plt
    import seaborn as sns
    import numpy as np
    
    charts_html = ''
    
    # Configuration du style
    sns.set_style("whitegrid")
    plt.rcParams['figure.figsize'] = (14, 8)
    plt.rcParams['font.size'] = 10
    
    # Obtenir les champs à exclure pour cette campagne
    excluded_fields = get_campaign_excluded_fields(campaign)
    
    # Pour chaque modèle (normalement un seul pour _max40)
    for model, data in models_data.items():
        model_name = model.replace('_', ' ').title()
        
        # Graphique 1: Précision par champ
        perf_by_field = data.get('performance_par_champ', {})
        if perf_by_field:
            field_names = []
            field_precisions = []
            field_completions = []
            
            for field, perf in perf_by_field.items():
                if isinstance(perf, dict):
                    # Exclure les champs metadata
                    if 'filename' in field.lower() or field.startswith('_'):
                        continue
                    
                    # Exclure les champs spécifiques à la campagne
                    if field in excluded_fields:
                        continue
                    
                    precision = perf.get('precision', perf.get('nombre_corrects', 0) / max(perf.get('nombre_evaluations', 1), 1)) * 100
                    completion = perf.get('taux_presence', perf.get('nombre_evaluations', 0) / max(perf.get('nombre_attendus', 1), 1)) * 100
                    
                    field_names.append(field)
                    field_precisions.append(precision)
                    field_completions.append(completion)
            
            if field_names:
                # Trier par précision
                sorted_data = sorted(zip(field_names, field_precisions, field_completions), key=lambda x: x[1])
                field_names, field_precisions, field_completions = zip(*sorted_data) if sorted_data else ([], [], [])
                
                # Créer le graphique
                fig, ax = plt.subplots(figsize=(12, max(8, len(field_names) * 0.4)))
                y_pos = np.arange(len(field_names))
                
                bars = ax.barh(y_pos, field_precisions, color='#667eea', alpha=0.7)
                ax.set_yticks(y_pos)
                ax.set_yticklabels(field_names)
                ax.set_xlabel('Précision (%)', fontsize=12)
                ax.set_title(f'Précision par Champ - {campaign.upper()} ({model_name})', fontsize=14, fontweight='bold')
                ax.set_xlim(0, 100)
                ax.grid(axis='x', alpha=0.3)
                
                # Ajouter les valeurs sur les barres
                for i, (bar, prec) in enumerate(zip(bars, field_precisions)):
                    ax.text(bar.get_width() + 1, bar.get_y() + bar.get_height()/2, 
                           f'{prec:.1f}%', va='center', fontsize=9)
                
                plt.tight_layout()
                
                # Encoder en base64
                import io
                buf = io.BytesIO()
                plt.savefig(buf, format='png', dpi=150, bbox_inches='tight')
                buf.seek(0)
                chart1_base64 = base64.b64encode(buf.read()).decode('utf-8')
                plt.close()
                
                charts_html += f'''
    <div class="chart-container">
        <h3 style="margin-bottom: 15px;">📊 Précision par Champ - {campaign.upper()}</h3>
        <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(400px, 1fr)); gap: 20px;">
            <div>
                <h4 style="text-align: center; margin-bottom: 10px;">{model_name}</h4>
                <img src="data:image/png;base64,{chart1_base64}" alt="Précision par Champ - {campaign}" style="width: 100%; height: auto; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.1);">
            </div>
        </div>
    </div>'''
        
        # Graphique 2: Précision vs Extraction (scatter plot)
        if field_names and field_precisions and field_completions:
            fig, ax = plt.subplots(figsize=(10, 8))
            
            scatter = ax.scatter(field_completions, field_precisions, s=100, alpha=0.6, c='#667eea', edgecolors='black', linewidth=1)
            
            # Ajouter les labels des champs
            for i, field in enumerate(field_names):
                ax.annotate(field, (field_completions[i], field_precisions[i]), 
                           fontsize=8, alpha=0.7, xytext=(5, 5), textcoords='offset points')
            
            ax.set_xlabel('Taux de Complétion (%)', fontsize=12)
            ax.set_ylabel('Précision (%)', fontsize=12)
            ax.set_title(f'Précision vs Extraction - {campaign.upper()} ({model_name})', fontsize=14, fontweight='bold')
            ax.set_xlim(0, 105)
            ax.set_ylim(0, 105)
            ax.grid(True, alpha=0.3)
            
            # Lignes de référence
            ax.axhline(y=50, color='orange', linestyle='--', alpha=0.5, label='Précision 50%')
            ax.axvline(x=50, color='orange', linestyle='--', alpha=0.5, label='Complétion 50%')
            ax.legend()
            
            plt.tight_layout()
            
            # Encoder en base64
            buf = io.BytesIO()
            plt.savefig(buf, format='png', dpi=150, bbox_inches='tight')
            buf.seek(0)
            chart2_base64 = base64.b64encode(buf.read()).decode('utf-8')
            plt.close()
            
            charts_html += f'''
    <div class="chart-container">
        <h3 style="margin-bottom: 15px;">🎯 Précision vs Extraction - Visualisation de l'Équilibre</h3>
        <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(400px, 1fr)); gap: 20px;">
            <div>
                <h4 style="text-align: center; margin-bottom: 10px;">{model_name}</h4>
                <img src="data:image/png;base64,{chart2_base64}" alt="Précision vs Extraction - {campaign}" style="width: 100%; height: auto; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.1);">
            </div>
        </div>
    </div>'''
        
        # Graphiques par type de document (générés dans generate_document_type_charts_only)
        pass
    
    return charts_html

def generate_document_type_charts_only(campaign: str, models_data: Dict) -> str:
    """Génère uniquement les graphiques par type de document (sans les graphiques par campagne)"""
    charts_html = ''
    
    # Obtenir les champs à exclure pour cette campagne
    excluded_fields = get_campaign_excluded_fields(campaign)
    
    # Pour chaque modèle (normalement un seul pour _max40)
    for model, data in models_data.items():
        model_name = model.replace('_', ' ').title()
        
        # Graphiques par type de document - utiliser les données recalculées
        performance_par_type = calculate_performance_by_document_type(data, campaign.lower())
        if performance_par_type:
            charts_html += generate_document_type_charts(campaign, model_name, performance_par_type, excluded_fields)
    
    return charts_html

def generate_document_type_charts(campaign: str, model_name: str, performance_par_type: Dict, excluded_fields: set) -> str:
    """Génère les graphiques par type de document (2 graphiques par type: précision par champ et précision vs extraction)"""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import seaborn as sns
    import numpy as np
    import io
    import json
    from pathlib import Path
    from collections import defaultdict
    
    charts_html = ''
    
    # Configuration du style
    sns.set_style("whitegrid")
    plt.rcParams['figure.figsize'] = (14, 8)
    plt.rcParams['font.size'] = 10
    
    # Charger les données détaillées pour calculer les performances par champ par type de document
    # Chercher le fichier detailed_results.jsonl en utilisant les mêmes règles que load_campaign_data_max40
    results_dir = Path('new_process/results/results/gemini_pro_2_5')
    campaign_dirs = []
    
    # Cas spécial pour Speedy : utiliser speedy_multi_docs_max40 (sans timestamp)
    if campaign.lower() == 'speedy':
        speedy_dir = results_dir / 'speedy_multi_docs_max40'
        if speedy_dir.exists() and speedy_dir.is_dir():
            campaign_dirs = [speedy_dir]
    else:
        # Pour les autres campagnes : chercher les dossiers se terminant par _max40 et contenant 944
        for campaign_dir in results_dir.iterdir():
            if not campaign_dir.is_dir():
                continue
            if campaign_dir.name.endswith('_max40') and campaign.lower() in campaign_dir.name.lower() and '944' in campaign_dir.name:
                campaign_dirs.append(campaign_dir)
        
        # Si aucun résultat 944 trouvé, chercher tous les _max40 (fallback)
        if not campaign_dirs:
            for campaign_dir in results_dir.iterdir():
                if not campaign_dir.is_dir():
                    continue
                if campaign_dir.name.endswith('_max40') and campaign.lower() in campaign_dir.name.lower():
                    campaign_dirs.append(campaign_dir)
    
    # Trier par nom pour obtenir le plus récent
    if campaign_dirs:
        campaign_dirs.sort(key=lambda x: x.name, reverse=True)
    
    detailed_data_by_type = {}
    if campaign_dirs:
        detailed_file = campaign_dirs[0] / 'detailed_results.jsonl'
        if detailed_file.exists():
            with open(detailed_file, 'r', encoding='utf-8') as f:
                for line in f:
                    if line.strip():
                        try:
                            doc = json.loads(line)
                            doc_type = doc.get('type_document', 'unknown')
                            if doc_type not in detailed_data_by_type:
                                detailed_data_by_type[doc_type] = []
                            detailed_data_by_type[doc_type].append(doc)
                        except json.JSONDecodeError:
                            continue
    
    # Pour chaque type de document
    for doc_type, perf_type in performance_par_type.items():
        type_name = doc_type.replace('_', ' ').title()
        
        # Calculer les performances par champ pour ce type de document
        field_stats = defaultdict(lambda: {
            'correct': 0,
            'evaluated': 0,
            'expected': 0,
            'present': 0
        })
        
        if doc_type in detailed_data_by_type:
            for doc in detailed_data_by_type[doc_type]:
                champs_evalues = doc.get('champs_evalues')
                
                # Si champs_evalues est None ou vide {}, le recalculer depuis donnees_extraites et donnees_verite_terrain
                if champs_evalues is None or (isinstance(champs_evalues, dict) and len(champs_evalues) == 0):
                    donnees_extraites = doc.get('donnees_extraites', {}) or {}
                    donnees_verite_terrain = doc.get('donnees_verite_terrain', {}) or {}
                    
                    if donnees_extraites and donnees_verite_terrain:
                        try:
                            # Créer un MetricsEvaluator pour recalculer les champs_evalues
                            from src.common.evaluation_metrics import MetricsEvaluator
                            from src.common.campaign_config import get_campaign_config
                            from src.common.pydantic_schemas import get_schema_class
                            
                            campaign_config = get_campaign_config(campaign.lower())
                            schema_class = get_schema_class(campaign.lower())
                            metrics_evaluator = MetricsEvaluator(campaign_config, schema_class)
                            
                            # Évaluer le document
                            evaluation_results = metrics_evaluator.evaluate_document(
                                donnees_extraites,
                                donnees_verite_terrain,
                                document_type=doc_type,
                                campaign_name=campaign.lower()
                            )
                            
                            champs_evalues = evaluation_results.get('champs_evalues', {})
                        except Exception:
                            # Si erreur, utiliser un dictionnaire vide
                            champs_evalues = {}
                else:
                    # S'assurer que champs_evalues est un dict
                    if not isinstance(champs_evalues, dict):
                        champs_evalues = {}
                
                if champs_evalues and isinstance(champs_evalues, dict) and len(champs_evalues) > 0:
                    # Exclure les champs spécifiques selon la campagne
                    campaign_excluded = []
                    if campaign.lower() == 'nathan':
                        campaign_excluded = ['adresse', 'complement_adresse', 'code_postal', 'ville', 'pays']
                    elif campaign.lower() == 'vileda':
                        campaign_excluded = ['adresse', 'complement_adresse', 'code_postal', 'ville', 'pays', 'nom', 'prenom']
                    
                    for field_name, field_eval in champs_evalues.items():
                        # Exclure les champs metadata et exclus
                        if 'filename' in field_name.lower() or field_name.startswith('_') or field_name in excluded_fields or field_name in campaign_excluded:
                            continue
                        
                        if not isinstance(field_eval, dict):
                            continue
                        
                        stats = field_stats[field_name]
                        if field_eval.get('attendu') is not None:
                            stats['expected'] += 1
                            stats['evaluated'] += 1
                        
                        if field_eval.get('present', False):
                            stats['present'] += 1
                        
                        if field_eval.get('correct', False):
                            stats['correct'] += 1
        
        # Préparer les données pour les graphiques
        field_names = []
        field_precisions = []
        field_completions = []
        
        for field_name, stats in field_stats.items():
            if stats['evaluated'] > 0:
                precision = (stats['correct'] / stats['evaluated']) * 100
                completion = (stats['present'] / stats['expected']) * 100 if stats['expected'] > 0 else 0
                
                field_names.append(field_name)
                field_precisions.append(precision)
                field_completions.append(completion)
        
        if not field_names:
            # Si pas de données par champ, utiliser les métriques globales
            precision_type = perf_type.get('precision_moyenne', 0)
            if isinstance(precision_type, float) and precision_type <= 1.0:
                precision_type = precision_type * 100
            
            completion_type = perf_type.get('taux_completion', perf_type.get('completion_moyenne', 0))
            if isinstance(completion_type, float) and completion_type <= 1.0:
                completion_type = completion_type * 100
            
            nb_docs = perf_type.get('nombre_documents', perf_type.get('total_documents', 0))
            
            # Graphique simple avec métriques globales
            # Pour Nathan Facture, n'afficher que la précision (la complétion est déjà dans l'autre graphique)
            if campaign.lower() == 'nathan' and doc_type == 'facture':
                fig, ax = plt.subplots(figsize=(6, 6))
                metrics = ['Précision']
                values = [precision_type]
                colors = ['#667eea']
                bars = ax.bar(metrics, values, color=colors, alpha=0.7, edgecolor='black', linewidth=1.5)
                ax.set_ylabel('Pourcentage (%)', fontsize=12)
                ax.set_title(f'Performance {type_name} - {campaign.upper()}\n({nb_docs} documents)', fontsize=14, fontweight='bold')
                ax.set_ylim(0, 100)
                ax.grid(axis='y', alpha=0.3)
                for bar, val in zip(bars, values):
                    ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 2, 
                           f'{val:.1f}%', ha='center', va='bottom', fontsize=11, fontweight='bold')
            else:
                fig, ax = plt.subplots(figsize=(10, 6))
                metrics = ['Précision', 'Complétion']
                values = [precision_type, completion_type]
                colors = ['#667eea', '#4ECDC4']
                bars = ax.bar(metrics, values, color=colors, alpha=0.7, edgecolor='black', linewidth=1.5)
                ax.set_ylabel('Pourcentage (%)', fontsize=12)
                ax.set_title(f'Performance {type_name} - {campaign.upper()}\n({nb_docs} documents)', fontsize=14, fontweight='bold')
                ax.set_ylim(0, 100)
                ax.grid(axis='y', alpha=0.3)
                for bar, val in zip(bars, values):
                    ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 2, 
                           f'{val:.1f}%', ha='center', va='bottom', fontsize=11, fontweight='bold')
            plt.tight_layout()
            buf = io.BytesIO()
            plt.savefig(buf, format='png', dpi=150, bbox_inches='tight')
            buf.seek(0)
            chart1_base64 = base64.b64encode(buf.read()).decode('utf-8')
            plt.close()
            
            # Graphique 2: Scatter
            fig, ax = plt.subplots(figsize=(8, 8))
            ax.scatter([completion_type], [precision_type], s=300, alpha=0.7, c='#667eea', 
                      edgecolors='black', linewidth=2, zorder=3)
            ax.annotate(type_name, (completion_type, precision_type), 
                       fontsize=12, fontweight='bold', xytext=(10, 10), 
                       textcoords='offset points', bbox=dict(boxstyle='round,pad=0.5', 
                       facecolor='yellow', alpha=0.7))
            ax.set_xlabel('Taux de Complétion (%)', fontsize=12)
            ax.set_ylabel('Précision (%)', fontsize=12)
            ax.set_title(f'Précision vs Complétion - {type_name}\n{campaign.upper()}', fontsize=14, fontweight='bold')
            ax.set_xlim(0, 105)
            ax.set_ylim(0, 105)
            ax.grid(True, alpha=0.3)
            ax.axhline(y=50, color='orange', linestyle='--', alpha=0.5, label='Précision 50%')
            ax.axvline(x=50, color='orange', linestyle='--', alpha=0.5, label='Complétion 50%')
            ax.legend()
            plt.tight_layout()
            buf = io.BytesIO()
            plt.savefig(buf, format='png', dpi=150, bbox_inches='tight')
            buf.seek(0)
            chart2_base64 = base64.b64encode(buf.read()).decode('utf-8')
            plt.close()
        else:
            # Graphique 1: Précision par champ pour ce type de document
            if field_names:
                # Trier par précision
                sorted_data = sorted(zip(field_names, field_precisions, field_completions), key=lambda x: x[1])
                field_names, field_precisions, field_completions = zip(*sorted_data) if sorted_data else ([], [], [])
                
                fig, ax = plt.subplots(figsize=(12, max(8, len(field_names) * 0.4)))
                y_pos = np.arange(len(field_names))
                
                bars = ax.barh(y_pos, field_precisions, color='#667eea', alpha=0.7)
                ax.set_yticks(y_pos)
                ax.set_yticklabels(field_names)
                ax.set_xlabel('Précision (%)', fontsize=12)
                ax.set_title(f'Précision par Champ - {type_name} ({campaign.upper()})', fontsize=14, fontweight='bold')
                ax.set_xlim(0, 100)
                ax.grid(axis='x', alpha=0.3)
                
                # Ajouter les valeurs sur les barres
                for i, (bar, prec) in enumerate(zip(bars, field_precisions)):
                    ax.text(bar.get_width() + 1, bar.get_y() + bar.get_height()/2, 
                           f'{prec:.1f}%', va='center', fontsize=9)
                
                plt.tight_layout()
                buf = io.BytesIO()
                plt.savefig(buf, format='png', dpi=150, bbox_inches='tight')
                buf.seek(0)
                chart1_base64 = base64.b64encode(buf.read()).decode('utf-8')
                plt.close()
            else:
                chart1_base64 = None
            
            # Graphique 2: Précision vs Extraction (scatter plot)
            if field_names and field_precisions and field_completions:
                fig, ax = plt.subplots(figsize=(10, 8))
                
                scatter = ax.scatter(field_completions, field_precisions, s=100, alpha=0.6, c='#667eea', edgecolors='black', linewidth=1)
                
                # Ajouter les labels des champs
                for i, field in enumerate(field_names):
                    ax.annotate(field, (field_completions[i], field_precisions[i]), 
                               fontsize=8, alpha=0.7, xytext=(5, 5), textcoords='offset points')
                
                ax.set_xlabel('Taux de Complétion (%)', fontsize=12)
                ax.set_ylabel('Précision (%)', fontsize=12)
                ax.set_title(f'Précision vs Extraction - {type_name} ({campaign.upper()})', fontsize=14, fontweight='bold')
                ax.set_xlim(0, 105)
                ax.set_ylim(0, 105)
                ax.grid(True, alpha=0.3)
                
                # Lignes de référence
                ax.axhline(y=50, color='orange', linestyle='--', alpha=0.5, label='Précision 50%')
                ax.axvline(x=50, color='orange', linestyle='--', alpha=0.5, label='Complétion 50%')
                ax.legend()
                
                plt.tight_layout()
                buf = io.BytesIO()
                plt.savefig(buf, format='png', dpi=150, bbox_inches='tight')
                buf.seek(0)
                chart2_base64 = base64.b64encode(buf.read()).decode('utf-8')
                plt.close()
            else:
                chart2_base64 = None
        
        # Générer le HTML pour ces graphiques
        if chart1_base64 and chart2_base64:
            charts_html += f'''
    <div class="chart-container">
        <h3 style="margin-bottom: 15px;">📄 Performance par Type de Document - {type_name}</h3>
        <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(400px, 1fr)); gap: 20px;">
            <div>
                <h4 style="text-align: center; margin-bottom: 10px;">Précision par Champ - {type_name}</h4>
                <img src="data:image/png;base64,{chart1_base64}" alt="Précision par Champ {type_name} - {campaign}" style="width: 100%; height: auto; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.1);">
            </div>
            <div>
                <h4 style="text-align: center; margin-bottom: 10px;">Précision vs Extraction - {type_name}</h4>
                <img src="data:image/png;base64,{chart2_base64}" alt="Précision vs Extraction {type_name} - {campaign}" style="width: 100%; height: auto; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.1);">
            </div>
        </div>
    </div>'''
    
    return charts_html

def get_default_css_style():
    """Retourne les styles CSS par défaut si le template n'existe pas"""
    return '''<style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }
        
        body {
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            padding: 20px;
            color: #333;
        }
        
        .container {
            max-width: 1400px;
            margin: 0 auto;
            background: white;
            border-radius: 20px;
            box-shadow: 0 20px 60px rgba(0,0,0,0.3);
            overflow: hidden;
        }
        
        header {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 40px;
            text-align: center;
        }
        
        header h1 {
            font-size: 2.5em;
            margin-bottom: 10px;
        }
        
        header p {
            font-size: 1.2em;
            opacity: 0.9;
        }
        
        .stats-bar {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 20px;
            padding: 30px;
            background: #f8f9fa;
            border-bottom: 3px solid #667eea;
        }
        
        .stat-card {
            background: white;
            padding: 20px;
            border-radius: 10px;
            box-shadow: 0 4px 6px rgba(0,0,0,0.1);
            text-align: center;
        }
        
        .stat-value {
            font-size: 2.5em;
            font-weight: bold;
            color: #667eea;
            margin-bottom: 5px;
        }
        
        .stat-label {
            font-size: 0.9em;
            color: #666;
            text-transform: uppercase;
        }
        
        .content {
            padding: 40px;
        }
        
        .section {
            margin-bottom: 80px;
            padding-top: 20px;
            clear: both;
        }
        
        .section-title {
            font-size: 2.2em;
            color: #667eea;
            margin-bottom: 20px;
            padding-bottom: 15px;
            border-bottom: 4px solid #667eea;
        }
        
        .section-number {
            display: inline-block;
            background: #667eea;
            color: white;
            width: 50px;
            height: 50px;
            line-height: 50px;
            border-radius: 50%;
            text-align: center;
            font-size: 1.5em;
            margin-right: 15px;
            vertical-align: middle;
        }
        
        .campaign-card {
            background: #f8f9fa;
            padding: 30px;
            border-radius: 15px;
            margin-bottom: 40px;
            box-shadow: 0 4px 6px rgba(0,0,0,0.1);
        }
        
        .campaign-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 25px;
            padding-bottom: 15px;
            border-bottom: 3px solid;
        }
        
        .campaign-title {
            font-size: 1.8em;
            font-weight: bold;
        }
        
        .campaign-description {
            font-size: 1.1em;
            opacity: 0.8;
        }
        
        .model-comparison {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
            gap: 20px;
            margin-top: 20px;
        }
        
        .model-card {
            background: white;
            padding: 20px;
            border-radius: 10px;
            border-left: 5px solid;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }
        
        .model-name {
            font-size: 1.3em;
            font-weight: bold;
            margin-bottom: 15px;
        }
        
        .metric-row {
            display: flex;
            justify-content: space-between;
            padding: 8px 0;
            border-bottom: 1px solid #eee;
        }
        
        .metric-label {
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
        
        .insight-box {
            background: #e3f2fd;
            padding: 20px;
            border-radius: 10px;
            margin-bottom: 20px;
            border-left: 4px solid #2196f3;
        }
        
        .insight-box.warning {
            background: #fff3cd;
            border-left-color: #ffc107;
        }
        
        .insight-box.success {
            background: #d4edda;
            border-left-color: #28a745;
        }
        
        .insight-box.danger {
            background: #f8d7da;
            border-left-color: #dc3545;
        }
        
        .insight-title {
            font-size: 1.2em;
            font-weight: bold;
            margin-bottom: 10px;
            color: #2196f3;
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
        
        .comparison-table {
            width: 100%;
            border-collapse: collapse;
            margin-top: 20px;
            background: white;
            border-radius: 10px;
            overflow: hidden;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }
        
        .comparison-table th,
        .comparison-table td {
            padding: 12px;
            text-align: left;
            border-bottom: 1px solid #ddd;
        }
        
        .comparison-table th {
            background: #667eea;
            color: white;
            font-weight: 600;
        }
        
        .comparison-table tr:hover {
            background: #f5f5f5;
        }
        
        .chart-container {
            margin: 40px 0;
            padding: 20px;
            background: #f8f9fa;
            border-radius: 12px;
            box-shadow: 0 2px 8px rgba(0,0,0,0.1);
        }
        
        .chart-container img {
            max-width: 100%;
            height: auto;
            border-radius: 8px;
        }
        
        footer {
            background: #f8f9fa;
            padding: 30px;
            text-align: center;
            color: #666;
            border-top: 3px solid #667eea;
        }
    </style>'''

def generate_html_content_max40(all_data, model_averages, total_participations, total_campaigns, best_precision, best_model, global_exploitability=0.0):
    """Génère le contenu HTML complet - adapté pour _max40 avec performances par type de document"""
    
    # Lire le template HTML de base depuis le fichier modèle
    template_file = Path('analysis_dspy/rapport_evaluations_multi_modeles_dspy.html')
    if template_file.exists():
        with open(template_file, 'r', encoding='utf-8') as f:
            html_template = f.read()
    else:
        html_template = ''
    
    # Extraire le style CSS du template
    style_start = html_template.find('<style>') if html_template else -1
    style_end = html_template.find('</style>') if html_template else -1
    if style_start != -1 and style_end != -1:
        css_style = html_template[style_start:style_end + 8]
    else:
        # Utiliser les styles par défaut
        css_style = get_default_css_style()
    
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
        campaign_html = generate_campaign_section_max40(
            campaign, all_data, campaign_colors.get(campaign, '#667eea'),
            campaign_descriptions.get(campaign, ''), section_num
        )
        campaigns_sections.append(campaign_html)
    
    # Construire le HTML final
    best_model_name = best_model.replace('_', ' ').title() if best_model else 'N/A'
    date = datetime.now().strftime('%d %B %Y à %H:%M')
    
    # Calculer quelques statistiques pour les remarques
    total_docs_by_type = {}
    avg_precision_by_type = {}
    
    for model, campaigns_data in all_data.items():
        for campaign, data in campaigns_data.items():
            # Utiliser les données recalculées pour l'analyse
            perf_by_type = calculate_performance_by_document_type(data, campaign.lower())
            for doc_type, perf in perf_by_type.items():
                if doc_type not in total_docs_by_type:
                    total_docs_by_type[doc_type] = 0
                    avg_precision_by_type[doc_type] = []
                
                total_docs_by_type[doc_type] += perf.get('nombre_documents', 0)
                precision = perf.get('precision_moyenne', 0)
                if isinstance(precision, float) and precision <= 1.0:
                    precision = precision * 100
                avg_precision_by_type[doc_type].append(precision)
    
    # Calculer les moyennes par type
    for doc_type in avg_precision_by_type:
        if avg_precision_by_type[doc_type]:
            avg_precision_by_type[doc_type] = sum(avg_precision_by_type[doc_type]) / len(avg_precision_by_type[doc_type])
        else:
            avg_precision_by_type[doc_type] = 0
    
    # Générer les remarques pertinentes
    remarks_html = ''
    if avg_precision_by_type:
        remarks_html = '<div class="insight-box" style="margin-top: 30px;">'
        remarks_html += '<div class="insight-title">📊 Analyse des Performances par Type de Document</div>'
        remarks_html += '<p>Analyse détaillée des résultats obtenus sur un échantillon de 40 documents maximum par campagne :</p>'
        remarks_html += '<ul style="padding-left: 20px; line-height: 1.8; margin-top: 15px;">'
        
        for doc_type, avg_prec in sorted(avg_precision_by_type.items(), key=lambda x: x[1], reverse=True):
            type_name = doc_type.replace('_', ' ').title()
            total_docs = total_docs_by_type.get(doc_type, 0)
            remarks_html += f'<li><strong>{type_name}:</strong> {total_docs} documents analysés, précision moyenne de {avg_prec:.1f}%'
            if avg_prec >= 75:
                remarks_html += ' - <span style="color: #4caf50;">Performance excellente</span>'
            elif avg_prec >= 60:
                remarks_html += ' - <span style="color: #4ECDC4;">Performance correcte avec marges d\'amélioration</span>'
            elif avg_prec >= 40:
                remarks_html += ' - <span style="color: #ff9800;">Performance nécessitant des optimisations</span>'
            else:
                remarks_html += ' - <span style="color: #f44336;">Performance faible nécessitant des optimisations importantes</span>'
            remarks_html += '</li>'
        
        remarks_html += '</ul>'
        remarks_html += '</div>'
    
    # Construire le HTML complet
    html = f'''<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Rapport d'Évaluation - Résultats _max40</title>
    {css_style}
</head>
<body>
    <div class="container">
        
    <header>
        <h1>📊 Rapport d'Évaluation - Résultats _max40</h1>
        <p>Analyse des Performances d'Extraction - Modèle Gemini Pro 2.5</p>
        <p style="font-size: 0.9em; margin-top: 10px;">{total_participations} participations analysées - {total_campaigns} campagnes - Maximum 40 documents par campagne</p>
    </header>
    
    <div class="content">
        
    <div class="section">
        <h2 class="section-title">
            <span class="section-number">1</span>
            Métriques d'Évaluation
        </h2>
        
        <div class="insight-box" style="border-left-color: #4ECDC4;">
            <div class="insight-title">📋 Évaluation sur Échantillon Limité</div>
            <p><strong>Spécificité de cette évaluation :</strong></p>
            <ul style="padding-left: 20px; line-height: 1.8;">
                <li><strong>Échantillon :</strong> Maximum 40 documents par campagne pour permettre une évaluation rapide et ciblée</li>
                <li><strong>Modèle testé :</strong> Gemini Pro 2.5 uniquement</li>
                <li><strong>Types de documents :</strong> Analyse séparée par type de document (facture, code-barres, numéro de série, carte grise, etc.)</li>
                <li><strong>Focus :</strong> Les performances sont détaillées par type de document pour identifier les points forts et les axes d'amélioration</li>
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
            </div>
            
            <div class="model-card" style="border-left-color: #ff9800;">
                <div class="model-name" style="color: #ff9800;">Taux de Complétion</div>
                <p><strong>Définition :</strong> Pourcentage moyen de champs présents (extraits) vs champs attendus.</p>
                <p style="margin-top: 10px;"><strong>Calcul :</strong> Pour chaque document, on calcule (nombre de champs extraits / nombre de champs attendus), puis on fait la moyenne.</p>
                <p style="margin-top: 10px;"><strong>Interprétation :</strong> Mesure la capacité du modèle à tenter d'extraire tous les champs. Un taux élevé avec une précision faible indique que le modèle extrait beaucoup mais se trompe souvent.</p>
            </div>
            
            <div class="model-card" style="border-left-color: #9c27b0;">
                <div class="model-name" style="color: #9c27b0;">Taux d'Exploitabilité</div>
                <p><strong>Définition :</strong> Pourcentage de documents qui <strong>ne nécessitent pas de post-traitement</strong> après extraction.</p>
                <p style="margin-top: 10px;"><strong>Calcul :</strong> (Nombre de documents avec précision >= 80% / Nombre total de documents) × 100</p>
                <p style="margin-top: 10px;"><strong>Critère d'exploitabilité :</strong> Un document est considéré comme exploitable si sa précision est >= 80%. Cela signifie que l'extraction est suffisamment fiable pour être utilisée directement en production <strong>sans post-traitement</strong> (corrections manuelles). En dessous de 80%, le document nécessite un post-traitement avant d'être utilisable.</p>
                <p style="margin-top: 10px;"><strong>Exemple concret :</strong> Si une campagne a 40 documents facture et que 26 ont une précision >= 80%, le taux d'exploitabilité est de 65% (26/40). Cela signifie que <strong>26 factures peuvent être utilisées directement sans post-traitement</strong>, tandis que <strong>14 nécessitent un post-traitement</strong> (corrections manuelles).</p>
                <p style="margin-top: 10px;"><strong>Différence avec la Précision Globale :</strong> La précision globale est la moyenne de toutes les précisions (même celles < 80%). Le taux d'exploitabilité indique combien de documents sont directement utilisables <strong>sans post-traitement</strong>.</p>
                <p style="margin-top: 10px;"><strong>Affichage dans le rapport :</strong> Le taux d'exploitabilité est affiché par type de document (facture, code_barres, etc.) car chaque type de document a ses propres caractéristiques et seuils de qualité.</p>
            </div>
        </div>
        
        <div class="insight-box warning" style="margin-top: 30px;">
            <div class="insight-title">⚠️ Notes Importantes sur le Calcul des Métriques</div>
            <ul style="padding-left: 20px; line-height: 1.8;">
                <li><strong>Exclusion des champs metadata :</strong> Les champs comme "facture_filename", "code_barre_emballage_filename", etc. sont exclus car ce sont des métadonnées, pas des données à extraire.</li>
                <li><strong>Gestion des valeurs de référence manquantes :</strong> Si un champ (même obligatoire) n'a pas de valeur de référence dans le CSV (ground truth = None), il n'est <strong>pas évalué et ne pénalise pas le modèle</strong>.</li>
                <li><strong>Évaluation par type de document :</strong> Chaque type de document (facture, code-barres, numéro de série, etc.) est évalué séparément avec ses propres métriques pour identifier précisément les forces et faiblesses du modèle.</li>
                <li><strong>Corrections appliquées :</strong> Les résultats incluent les corrections automatiques pour les erreurs de données identifiées (tolérance pour les codes-barres, normalisation des numéros de série, etc.).</li>
            </ul>
        </div>
        
        {remarks_html}
    </div>
    
    {''.join(campaigns_sections)}
    
    </div>
    
    <footer>
        <p style="font-size: 1.2em; margin-bottom: 10px;"><strong>Rapport d'Évaluation - Résultats _max40</strong></p>
        <p>Généré le {date}</p>
        <p style="margin-top: 10px; opacity: 0.8;">{total_participations} participations analysées - {total_campaigns} campagnes - Modèle: Gemini Pro 2.5</p>
        <p style="margin-top: 10px; opacity: 0.8; color: #4ECDC4;">⚡ Évaluation limitée à 40 documents maximum par campagne pour analyse rapide</p>
    </footer>
    
    </div>
</body>
</html>'''
    
    return html


def generate_html_report_max40(results_dir: Path, output_path: Path):
    """Génère le rapport HTML complet à partir des résultats _max40"""
    
    # Détecter automatiquement les modèles disponibles
    models = []
    model_dir = results_dir / 'gemini_pro_2_5'
    if model_dir.exists():
        models.append('gemini_pro_2_5')
    
    if not models:
        print(f"⚠️  Aucun modèle trouvé dans {results_dir}")
        return
    
    campaigns = ['beko', 'nathan', 'speedy', 'vileda', 'weber']
    
    all_data = {}
    for model in models:
        all_data[model] = {}
        for campaign in campaigns:
            data = load_campaign_data_max40(results_dir, model, campaign)
            if data:
                all_data[model][campaign] = data
                # nombre_participations peut être dans nombre_documents ou nombre_participations
                nb_participations = data.get('nombre_participations', data.get('nombre_documents', 0))
                print(f"✅ {model} - {campaign}: {nb_participations} participations")
    
    # Calculer les statistiques globales
    total_participations = 0
    total_campaigns = 0
    best_precision = 0
    best_model = None
    total_documents = 0
    total_exploitables = 0
    all_precisions = []  # Pour calculer la moyenne
    
    for model, campaigns_data in all_data.items():
        for campaign, data in campaigns_data.items():
            # nombre_participations peut être dans nombre_documents ou nombre_participations
            nb_participations = data.get('nombre_participations', data.get('nombre_documents', 0))
            total_participations += nb_participations
            total_campaigns += 1
            precision = data.get('precision_globale', 0) * 100
            all_precisions.append(precision)  # Ajouter à la liste pour la moyenne
            if precision > best_precision:
                best_precision = precision
                best_model = model
            
            # Calculer le nombre total de documents et exploitables depuis performance_par_type
            perf_by_type = data.get('performance_par_type', {})
            if perf_by_type:
                for perf in perf_by_type.values():
                    nb_docs = perf.get('nombre_documents', 0)
                    nb_exploitables_type = perf.get('nombre_exploitables', 0)
                    total_documents += nb_docs
                    total_exploitables += nb_exploitables_type
            else:
                # Fallback: utiliser les valeurs globales si performance_par_type n'existe pas
                nb_docs = data.get('nombre_documents', 0)
                nb_exploitables_campaign = data.get('nombre_exploitables', 0)
                total_documents += nb_docs
                total_exploitables += nb_exploitables_campaign
    
    # Calculer le taux d'exploitabilité global
    global_exploitability = (total_exploitables / total_documents * 100) if total_documents > 0 else 0.0
    
    # Calculer la précision globale moyenne (moyenne arithmétique de toutes les campagnes)
    avg_precision_global = sum(all_precisions) / len(all_precisions) if all_precisions else 0.0
    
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
    
    # Générer le HTML (utiliser la moyenne au lieu de la meilleure précision)
    html = generate_html_content_max40(all_data, model_averages, total_participations, total_campaigns, avg_precision_global, best_model, global_exploitability)
    
    # Encoder toutes les images référencées dans le HTML en base64
    html = find_and_encode_images_in_html(html, base_dir=Path('analysis'))
    
    # Sauvegarder
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(html)
    
    print(f"✅ Rapport HTML généré avec graphiques: {output_path}")


def main():
    """Fonction principale"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Génère un rapport HTML à partir des résultats _max40')
    parser.add_argument('--results-dir', type=str,
                       default='new_process/results/results',
                       help='Répertoire contenant les résultats')
    parser.add_argument('--output', type=str,
                       default='rapport_final/rapport_max40.html',
                       help='Fichier de sortie HTML')
    
    args = parser.parse_args()
    
    results_dir = Path(args.results_dir)
    if not results_dir.exists():
        print(f"❌ Répertoire introuvable: {results_dir}")
        return
    
    output_path = Path(args.output)
    
    print(f"🔍 Génération du rapport à partir des résultats _max40")
    print(f"📁 Répertoire: {results_dir}")
    print(f"📄 Sortie: {output_path}")
    
    generate_html_report_max40(results_dir, output_path)


if __name__ == "__main__":
    main()


