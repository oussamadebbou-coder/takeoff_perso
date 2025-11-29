"""
Script pour lancer l'évaluation de gemini_pro_2_5 sur les 5 campagnes dans Onyxia
Utilise les fichiers locaux (pas S3)
"""

import subprocess
import sys
import json
from pathlib import Path
from datetime import datetime
import time

campaigns = ['beko', 'nathan', 'speedy', 'vileda', 'weber']
model = 'gemini_pro_2_5'

# Mapping des campagnes vers les fichiers CSV v3
csv_files = {
    'beko': 'new_process/data/csv_filtres/df_beko_evaluation_filtered_v3.csv',
    'nathan': 'new_process/data/csv_filtres/df_nathan_evaluation_filtered_v3.csv',
    'speedy': 'new_process/data/csv_filtres/df_speedy_evaluation_filtered_v3.csv',
    'vileda': 'new_process/data/csv_filtres/df_vileda_evaluation_filtered_v3.csv',
    'weber': 'new_process/data/csv_filtres/df_weber_evaluation_filtered_v3.csv',
}

print("="*80)
print("ÉVALUATION GEMINI PRO 2.5 - ONYXIA")
print(f"Modèle: {model}")
print(f"Campagnes: {', '.join(campaigns)}")
print("="*80)
print("📁 Mode: Fichiers locaux (pas S3)")
print("📄 Utilisation des fichiers CSV v3 depuis new_process/data/csv_filtres/")

results = {}
start_time = datetime.now()

for idx, campaign in enumerate(campaigns, 1):
    print(f"\n{'='*80}")
    print(f"CAMPAGNE {idx}/5: {campaign.upper()}")
    print(f"{'='*80}")
    
    # Vérifier que le fichier CSV existe
    csv_path = csv_files.get(campaign)
    if not csv_path or not Path(csv_path).exists():
        print(f"❌ Fichier CSV introuvable: {csv_path}")
        results[campaign] = {'status': 'error', 'error': f'CSV file not found: {csv_path}'}
        continue
    
    print(f"📄 Fichier CSV: {csv_path}")
    
    # Lancer l'évaluation (mode local, pas S3)
    # Utiliser run_evaluation_multi_documents.py au lieu de run_evaluations_onyxia_multi_docs.py
    cmd = [
        sys.executable,
        'src/evaluation/run_evaluation_multi_documents.py',
        '--campaign', campaign,
        '--model', model,
        '--csv', csv_path,
    ]
    
    print(f"\n🚀 Commande: {' '.join(cmd)}")
    print(f"⏳ Lancement de l'évaluation...")
    print(f"   Début: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
    
    campaign_start = time.time()
    
    try:
        # Lancer en mode interactif pour voir les logs en temps réel
        result = subprocess.run(
            cmd,
            timeout=3600,  # 1 heure max par campagne
            text=True
        )
        
        campaign_duration = time.time() - campaign_start
        
        if result.returncode == 0:
            print(f"\n✅ Évaluation terminée avec succès")
            print(f"   Durée: {campaign_duration/60:.1f} minutes")
            
            # Chercher le dossier de résultats
            results_base = Path('results') / model
            if results_base.exists():
                # Chercher le dossier le plus récent pour cette campagne
                pattern = f"{campaign}_multi_docs*"
                matching_dirs = list(results_base.glob(pattern))
                if matching_dirs:
                    # Filtrer pour exclure les dossiers de test
                    matching_dirs = [d for d in matching_dirs if 'test_4_docs' not in d.name]
                    if matching_dirs:
                        latest_dir = max(matching_dirs, key=lambda p: p.stat().st_mtime)
                        
                        # Lire le fichier de résultats
                        results_file = latest_dir / 'campaign_summary.json'
                        if results_file.exists():
                            with open(results_file, 'r', encoding='utf-8') as f:
                                data = json.load(f)
                            
                            precision = data.get('precision_moyenne') or data.get('precision_globale') or data.get('precision', 0)
                            completion = data.get('taux_completion') or data.get('completion_rate', 0)
                            nb_docs = data.get('nombre_documents_total') or data.get('nombre_documents') or data.get('total_documents', 0)
                            nb_participations = data.get('nombre_participations', 0)
                            cout = data.get('cout_total') or data.get('total_cost', 0)
                            duree = data.get('duree_totale_ms') or data.get('total_duration_ms', 0)
                            
                            results[campaign] = {
                                'status': 'success',
                                'precision_moyenne': float(precision) if precision else 0,
                                'taux_completion': float(completion) if completion else 0,
                                'nombre_documents': int(nb_docs) if nb_docs else 0,
                                'nombre_participations': int(nb_participations) if nb_participations else 0,
                                'cout_total': float(cout) if cout else 0,
                                'duree_totale_ms': float(duree) if duree else 0,
                                'duree_script_minutes': campaign_duration / 60,
                                'results_dir': str(latest_dir)
                            }
                            
                            print(f"\n📊 Résultats:")
                            print(f"   Précision moyenne: {results[campaign]['precision_moyenne']:.2%}")
                            print(f"   Taux de complétion: {results[campaign]['taux_completion']:.2%}")
                            print(f"   Nombre de documents: {results[campaign]['nombre_documents']}")
                            print(f"   Nombre de participations: {results[campaign]['nombre_participations']}")
                            print(f"   Coût total: ${results[campaign]['cout_total']:.4f}")
                            print(f"   Durée: {results[campaign]['duree_totale_ms']/1000:.1f}s")
                            print(f"   Dossier: {latest_dir}")
                        else:
                            results[campaign] = {'status': 'success_no_results_file'}
                            print("⚠️  Évaluation réussie mais fichier campaign_summary.json non trouvé")
                    else:
                        results[campaign] = {'status': 'success_no_dir'}
                        print("⚠️  Évaluation réussie mais dossier de résultats non trouvé")
                else:
                    results[campaign] = {'status': 'success_no_dir'}
                    print("⚠️  Évaluation réussie mais dossier de résultats non trouvé")
            else:
                results[campaign] = {'status': 'success_no_results_dir'}
                print("⚠️  Évaluation réussie mais dossier results/ non trouvé")
        else:
            print(f"\n❌ Erreur lors de l'évaluation")
            print(f"   Code de retour: {result.returncode}")
            results[campaign] = {
                'status': 'error',
                'returncode': result.returncode,
            }
            
    except subprocess.TimeoutExpired:
        print(f"\n⏱️  Timeout: l'évaluation a pris plus d'1 heure")
        results[campaign] = {'status': 'timeout'}
    except KeyboardInterrupt:
        print(f"\n⚠️  Interruption utilisateur")
        results[campaign] = {'status': 'interrupted'}
        break
    except Exception as e:
        print(f"\n❌ Exception: {e}")
        results[campaign] = {'status': 'exception', 'error': str(e)}
    
    # Pause entre les campagnes pour éviter la surcharge
    if idx < len(campaigns):
        print(f"\n⏸️  Pause de 5 secondes avant la prochaine campagne...")
        time.sleep(5)

# Résumé final
total_duration = (datetime.now() - start_time).total_seconds()

print("\n" + "="*80)
print("RÉSUMÉ DES RÉSULTATS")
print("="*80)

for campaign in campaigns:
    if campaign in results:
        result = results[campaign]
        status = result.get('status', 'unknown')
        
        if status == 'success':
            print(f"\n{campaign.upper()}:")
            print(f"  ✅ Précision: {result['precision_moyenne']:.2%}")
            print(f"  ✅ Complétion: {result['taux_completion']:.2%}")
            print(f"  ✅ Documents: {result['nombre_documents']}")
            print(f"  ✅ Participations: {result['nombre_participations']}")
            print(f"  ✅ Coût: ${result['cout_total']:.4f}")
            print(f"  ✅ Durée: {result['duree_script_minutes']:.1f} min")
        elif status == 'error':
            print(f"\n{campaign.upper()}:")
            print(f"  ❌ Erreur (code: {result.get('returncode', 'N/A')})")
        elif status == 'timeout':
            print(f"\n{campaign.upper()}:")
            print(f"  ⏱️  Timeout")
        elif status == 'interrupted':
            print(f"\n{campaign.upper()}:")
            print(f"  ⚠️  Interrompu")
        else:
            print(f"\n{campaign.upper()}:")
            print(f"  ⚠️  {status}")

# Statistiques globales
successful = [r for r in results.values() if r.get('status') == 'success']
if successful:
    print(f"\n{'='*80}")
    print("STATISTIQUES GLOBALES")
    print(f"{'='*80}")
    
    avg_precision = sum(r['precision_moyenne'] for r in successful) / len(successful)
    avg_completion = sum(r['taux_completion'] for r in successful) / len(successful)
    total_docs = sum(r['nombre_documents'] for r in successful)
    total_participations = sum(r['nombre_participations'] for r in successful)
    total_cost = sum(r['cout_total'] for r in successful)
    total_duration_minutes = sum(r['duree_script_minutes'] for r in successful)
    
    print(f"\n✅ Campagnes réussies: {len(successful)}/{len(campaigns)}")
    print(f"📊 Précision moyenne: {avg_precision:.2%}")
    print(f"📊 Taux de complétion moyen: {avg_completion:.2%}")
    print(f"📊 Total documents évalués: {total_docs}")
    print(f"📊 Total participations: {total_participations}")
    print(f"💰 Coût total: ${total_cost:.4f}")
    print(f"⏱️  Durée totale: {total_duration_minutes:.1f} minutes ({total_duration_minutes/60:.1f} heures)")
    print(f"⏱️  Durée script: {total_duration/60:.1f} minutes")

print("\n" + "="*80)
print("ÉVALUATION TERMINÉE")
print("="*80)
print(f"Début: {start_time.strftime('%Y-%m-%d %H:%M:%S')}")
print(f"Fin: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
print(f"Durée totale: {total_duration/60:.1f} minutes")

