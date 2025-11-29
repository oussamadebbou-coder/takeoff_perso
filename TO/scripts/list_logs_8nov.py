#!/usr/bin/env python3
"""
Script pour lister les logs du 8 novembre et après avec leurs références
"""

import re
from pathlib import Path
from datetime import datetime
from collections import defaultdict

LOGS_DIR = Path('results_onyxia/logs_analys/gemini_pro_2_5/logs')
MIN_DATE = datetime(2024, 11, 8)

def extract_date_from_log_filename(filename: str):
    """Extrait la date depuis le nom de fichier log"""
    pattern = r'(\d{8})_(\d{6})'
    match = re.search(pattern, filename)
    if match:
        date_str = match.group(1)
        time_str = match.group(2)
        try:
            return datetime.strptime(f"{date_str}_{time_str}", "%Y%m%d_%H%M%S")
        except:
            return None
    return None

def extract_model_campaign(filename: str):
    """Extrait modèle et campagne"""
    # Enlever extension
    name = filename.replace('.log', '')
    
    # Enlever timestamp
    name = re.sub(r'_\d{8}_\d{6}$', '', name)
    
    # Détecter si optimized
    is_optimized = '_optimized' in name
    name = name.replace('_optimized', '')
    
    # Enlever _multi_docs
    name = name.replace('_multi_docs', '')
    
    # Modèles possibles
    models = [
        'gemini_flash_2_0',
        'gemini_flash_2_5', 
        'gemini_pro_2_5',
        'claude_sonnet_4_5',
        'gemini_flash_2_0_dspy',
        'gemini_flash_2_5_dspy',
        'gemini_pro_2_5_dspy',
    ]
    
    model = None
    for m in models:
        if name.startswith(m):
            model = m
            break
    
    if model:
        campaign = name.replace(model + '_', '')
    else:
        # Fallback
        parts = name.split('_')
        if len(parts) >= 2:
            model = '_'.join(parts[:-1])
            campaign = parts[-1]
        else:
            return None, None, False
    
    return model, campaign, is_optimized

def main():
    print("=" * 80)
    print("LOGS DU 8 NOVEMBRE 2024 ET APRÈS")
    print("=" * 80)
    print()
    
    if not LOGS_DIR.exists():
        print(f"❌ Dossier introuvable : {LOGS_DIR}")
        return
    
    log_files = list(LOGS_DIR.glob('*.log'))
    
    # Filtrer par date
    recent_logs = []
    for log_file in log_files:
        log_date = extract_date_from_log_filename(log_file.name)
        if log_date and log_date >= MIN_DATE:
            model, campaign, is_optimized = extract_model_campaign(log_file.name)
            if model and campaign:
                recent_logs.append({
                    'file': log_file,
                    'date': log_date,
                    'model': model,
                    'campaign': campaign,
                    'optimized': is_optimized
                })
    
    recent_logs.sort(key=lambda x: (x['date'], x['model'], x['campaign']))
    
    print(f"📋 Logs trouvés : {len(recent_logs)}")
    print()
    
    # Grouper par modèle et campagne
    grouped = defaultdict(list)
    for log_info in recent_logs:
        key = f"{log_info['model']}_{log_info['campaign']}"
        grouped[key].append(log_info)
    
    print("=" * 80)
    print("RÉFÉRENCES DES LOGS (8 novembre et après)")
    print("=" * 80)
    print()
    
    for key in sorted(grouped.keys()):
        logs = grouped[key]
        # Prendre le plus récent
        latest = max(logs, key=lambda x: x['date'])
        
        model = latest['model']
        campaign = latest['campaign']
        is_optimized = latest['optimized']
        
        dspy_label = ' (DSPy)' if is_optimized else ''
        print(f"📄 {model} - {campaign.upper()}{dspy_label}")
        print(f"   📁 Log : {latest['file'].name}")
        print(f"   📅 Date : {latest['date'].strftime('%Y-%m-%d %H:%M:%S')}")
        
        # Dossier attendu
        if is_optimized:
            folder_name = f"{campaign}_multi_docs_optimized_max40"
        else:
            folder_name = f"{campaign}_multi_docs_max40"
        
        print(f"   📂 Dossier attendu : results_onyxia/logs_analys/{model}/{folder_name}/")
        print(f"   📊 Fichiers requis : campaign_summary.json, detailed_results.jsonl")
        print()
    
    # Sauvegarder la liste
    output_file = Path('analysis/logs_8nov_references.txt')
    output_file.parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write("LOGS DU 8 NOVEMBRE 2024 ET APRÈS\n")
        f.write("=" * 80 + "\n\n")
        for key in sorted(grouped.keys()):
            logs = grouped[key]
            latest = max(logs, key=lambda x: x['date'])
            model = latest['model']
            campaign = latest['campaign']
            is_optimized = latest['optimized']
            
            f.write(f"Modèle: {model}\n")
            f.write(f"Campagne: {campaign.upper()}\n")
            f.write(f"Type: {'DSPy (optimized)' if is_optimized else 'Baseline'}\n")
            f.write(f"Log: {latest['file'].name}\n")
            f.write(f"Date: {latest['date'].strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"Dossier: results_onyxia/logs_analys/{model}/{folder_name}/\n")
            f.write("\n" + "-" * 80 + "\n\n")
    
    print(f"📝 Références sauvegardées dans : {output_file}")
    print()
    print(f"📊 Total : {len(grouped)} évaluations uniques")

if __name__ == '__main__':
    main()

