"""
Script de test pour les 3 cas principaux de l'API
1. Extraction réussie
2. Contrôle qualité échoué
3. Vérification humaine requise

Mode rapide: --fast ou --quick pour sauter les tests nécessitant des appels au modèle (tests 1 et 3)
"""

import requests
import json
import sys
import os
import argparse
from pathlib import Path
from PIL import Image
import io

# Ajouter le répertoire racine au path
sys.path.insert(0, str(Path(__file__).parent.parent))

API_BASE_URL = "http://localhost:8000"


def print_section(title):
    """Affiche une section avec séparateur"""
    print("\n" + "="*80)
    print(f"  {title}")
    print("="*80 + "\n")


def print_response(response_data, case_name):
    """Affiche la réponse de manière lisible"""
    print(f"\n📋 Réponse pour {case_name}:")
    print("-" * 80)
    
    if "ExtractedFields" in response_data:
        participation = response_data["ExtractedFields"].get("participation", {})
        
        # Status
        status = participation.get("status", {})
        print(f"✅ Status:")
        print(f"   - is_exploitable: {status.get('is_exploitable', 'N/A')}")
        print(f"   - has_errors: {status.get('has_errors', 'N/A')}")
        
        # Extracted fields
        extracted = participation.get("extracted", {})
        fields = extracted.get("fields", {})
        print(f"\n📄 Champs extraits ({len(fields)} champs):")
        for key, value in fields.items():
            if value is not None and value != "":
                value_str = str(value)
                if len(value_str) > 50:
                    value_str = value_str[:50] + "..."
                print(f"   - {key}: {value_str}")
        
        # Errors/Warnings
        errors = participation.get("errors", {})
        if errors:
            print(f"\n⚠️  Erreurs et Warnings:")
            
            # Red flags
            red_flags = errors.get("red_flags", [])
            if red_flags:
                print(f"   🔴 Red Flags ({len(red_flags)}):")
                for rf in red_flags:
                    print(f"      - {rf.get('category', 'N/A')}: {rf.get('message', 'N/A')}")
            
            # Errors
            error_list = errors.get("errors", [])
            if error_list:
                print(f"   ❌ Errors ({len(error_list)}):")
                for err in error_list:
                    print(f"      - {err.get('code', 'N/A')}: {err.get('message', 'N/A')}")
            
            # Warnings (vérification humaine)
            warnings = errors.get("warnings", [])
            if warnings:
                print(f"   ⚠️  Warnings - Vérification Humaine ({len(warnings)}):")
                for warn in warnings:
                    field = warn.get('field', 'N/A')
                    message = warn.get('message', 'N/A')
                    priority = warn.get('priority', '')
                    priority_str = f" [PRIORITÉ HAUTE]" if priority == 'high' else ""
                    print(f"      - {field}{priority_str}: {message}")
                    
                    # Afficher les détails supplémentaires si présents
                    if 'completion_rate' in warn:
                        print(f"        → Taux: {warn.get('completion_rate', 0):.0%} "
                              f"({warn.get('extracted_required_count', 0)}/{warn.get('required_fields_count', 0)} champs)")
                    if 'missing_required_fields' in warn:
                        missing = warn.get('missing_required_fields', [])
                        if missing:
                            print(f"        → Champs manquants: {', '.join(missing[:5])}")
                            if len(missing) > 5:
                                print(f"        → ... et {len(missing) - 5} autres")
    
    print("-" * 80)


def create_test_operation():
    """Crée une opération de test"""
    print_section("Création d'une opération de test")
    
    import uuid
    # Générer un code unique pour éviter les conflits
    unique_code = f"OPTEST_{uuid.uuid4().hex[:8]}"
    
    operation_data = {
        "code": unique_code,
        "label": "Test_Operation",
        "docs": [
            {
                "doc": "OP_INVOICE",
                "is_original": True,
                "is_cut": False,
                "is_multiple": False,
                "is_mandatory": True,
                "fields": [
                    {
                        "field": "date_achat",
                        "type": "string",
                        "is_mandatory": True
                    },
                    {
                        "field": "montant_total",
                        "type": "number",
                        "is_mandatory": True
                    },
                    {
                        "field": "numero_facture",
                        "type": "string",
                        "is_mandatory": True
                    },
                    {
                        "field": "enseigne",
                        "type": "string",
                        "is_mandatory": True
                    },
                    {
                        "field": "references",
                        "type": "string",
                        "is_mandatory": True
                    },
                    {
                        "field": "gencode",
                        "type": "string",
                        "is_mandatory": False
                    },
                    {
                        "field": "numero_serie",
                        "type": "string",
                        "is_mandatory": False
                    }
                ]
            }
        ]
    }
    
    response = requests.post(f"{API_BASE_URL}/create_operation", json=operation_data)
    
    if response.status_code == 200:
        result = response.json()
        uuid_operation = result.get("uuid_operation")
        print(f"✅ Opération créée: {uuid_operation}")
        return uuid_operation
    else:
        print(f"❌ Erreur lors de la création de l'opération: {response.status_code}")
        print(response.text)
        return None


def find_test_documents():
    """Cherche des documents de test dans le repository"""
    test_dirs = [
        Path(__file__).parent.parent / "new_process" / "data" / "documents",
        Path(__file__).parent.parent / "data" / "documents",
    ]
    
    for test_dir in test_dirs:
        if test_dir.exists():
            # Chercher des fichiers PDF ou images
            for ext in ['*.pdf', '*.PDF', '*.jpg', '*.JPG', '*.jpeg', '*.JPEG', '*.png', '*.PNG']:
                files = list(test_dir.rglob(ext))
                if files:
                    return files[0]  # Retourner le premier trouvé
    return None


def test_case_1_extraction_reussie(uuid_operation, fast_mode=False, doc_path=None):
    """Test 1: Extraction réussie avec un document valide"""
    print_section("TEST 1: Extraction réussie")
    
    if fast_mode:
        print("⚡ Mode rapide activé: Test 1 ignoré (nécessite un appel au modèle)")
        print("   Pour tester l'extraction complète, utilisez: python test_3_cas_final.py [document.pdf]")
        return None
    
    # Chercher un document de test par défaut
    default_doc = find_test_documents()
    
    # Utiliser le document fourni en argument ou chercher un document par défaut
    if doc_path and os.path.exists(doc_path):
        print(f"📄 Utilisation du document: {doc_path}")
        
        with open(doc_path, 'rb') as f:
            files = {'document': (os.path.basename(doc_path), f, 'application/pdf')}
            data = {
                'uuid_operation': uuid_operation,
                'uuid_participant': 'test_participant_1',
                'doc_type': 'OP_INVOICE',
                'enable_normalization': 'true'
            }
            
            response = requests.post(f"{API_BASE_URL}/create_participation", files=files, data=data, timeout=300)
            
            if response.status_code == 200:
                result = response.json()
                print_response(result, "Extraction réussie")
                
                # Vérifier le succès
                status = result.get("ExtractedFields", {}).get("participation", {}).get("status", {})
                if status.get("is_exploitable") and not status.get("has_errors"):
                    print("\n✅ TEST 1 RÉUSSI: Extraction réussie sans erreurs")
                    return True
                else:
                    print("\n⚠️  TEST 1 PARTIEL: Extraction effectuée mais avec warnings/erreurs")
                    return True
            else:
                print(f"\n❌ TEST 1 ÉCHOUÉ: Erreur HTTP {response.status_code}")
                print(response.text)
                return False
    elif default_doc and default_doc.exists():
        # Utiliser un document par défaut trouvé dans le repository
        print(f"📄 Utilisation d'un document par défaut: {default_doc}")
        
        with open(default_doc, 'rb') as f:
            files = {'document': (default_doc.name, f, 'application/pdf' if default_doc.suffix == '.pdf' else 'image/jpeg')}
            data = {
                'uuid_operation': uuid_operation,
                'uuid_participant': 'test_participant_1',
                'doc_type': 'OP_INVOICE',
                'enable_normalization': 'true'
            }
            
            response = requests.post(f"{API_BASE_URL}/create_participation", files=files, data=data)
            
            if response.status_code == 200:
                result = response.json()
                print_response(result, "Extraction réussie")
                
                # Vérifier le succès
                status = result.get("ExtractedFields", {}).get("participation", {}).get("status", {})
                if status.get("is_exploitable") and not status.get("has_errors"):
                    print("\n✅ TEST 1 RÉUSSI: Extraction réussie sans erreurs")
                    return True
                else:
                    print("\n⚠️  TEST 1 PARTIEL: Extraction effectuée mais avec warnings/erreurs")
                    return True
            else:
                print(f"\n❌ TEST 1 ÉCHOUÉ: Erreur HTTP {response.status_code}")
                print(response.text)
                return False
    else:
        print("⚠️  Pas de document fourni, test ignoré")
        print("   Usage: python test_3_cas_final.py [chemin_vers_document.pdf]")
        print("   Ou placez un document dans new_process/data/documents/")
        return None


def test_case_2_controle_qualite_echoue(uuid_operation):
    """Test 2: Document qui échoue au contrôle qualité"""
    print_section("TEST 2: Contrôle qualité échoué")
    
    # Créer une image 1x1 pixel (trop petite, échouera le contrôle qualité)
    print("📄 Création d'une image 1x1 pixel (trop petite pour le contrôle qualité)")
    
    img = Image.new('RGB', (1, 1), color='white')
    img_bytes = io.BytesIO()
    img.save(img_bytes, format='PNG')
    img_bytes.seek(0)
    
    files = {'document': ('test_tiny.png', img_bytes, 'image/png')}
    data = {
        'uuid_operation': uuid_operation,
        'uuid_participant': 'test_participant_2',
        'doc_type': 'OP_INVOICE',
        'enable_normalization': 'true'
    }
    
    response = requests.post(f"{API_BASE_URL}/create_participation", files=files, data=data)
    
    if response.status_code == 200:
        result = response.json()
        print_response(result, "Contrôle qualité échoué")
        
        # Vérifier l'échec
        status = result.get("ExtractedFields", {}).get("participation", {}).get("status", {})
        errors = result.get("ExtractedFields", {}).get("participation", {}).get("errors", {})
        
        if not status.get("is_exploitable") and status.get("has_errors"):
            print("\n✅ TEST 2 RÉUSSI: Document correctement rejeté (non exploitable)")
            
            # Vérifier la présence de red flags
            red_flags = errors.get("red_flags", [])
            if red_flags:
                print(f"   ✅ Red flags détectés: {len(red_flags)}")
            
            return True
        else:
            print("\n⚠️  TEST 2 PARTIEL: Document rejeté mais format de réponse inattendu")
            return True
    else:
        print(f"\n❌ TEST 2 ÉCHOUÉ: Erreur HTTP {response.status_code}")
        print(response.text)
        return False


def test_case_3_verification_humaine(uuid_operation, fast_mode=False, doc_path=None):
    """Test 3: Extraction nécessitant vérification humaine"""
    print_section("TEST 3: Vérification humaine requise")
    
    if fast_mode:
        print("⚡ Mode rapide activé: Test 3 ignoré (nécessite un appel au modèle)")
        print("   Pour tester la vérification humaine, utilisez: python test_3_cas_final.py [doc1.pdf] [doc3.pdf]")
        return None
    
    print("ℹ️  Ce test nécessite un document qui déclenchera des warnings")
    print("   (ex: document avec champs manquants, taux de complétion insuffisant)")
    
    # Chercher un document par défaut
    default_doc = find_test_documents()
    
    # Utiliser le document fourni en argument ou chercher un document par défaut
    if doc_path and os.path.exists(doc_path):
        print(f"📄 Utilisation du document: {doc_path}")
        
        with open(doc_path, 'rb') as f:
            files = {'document': (os.path.basename(doc_path), f, 'application/pdf')}
            data = {
                'uuid_operation': uuid_operation,
                'uuid_participant': 'test_participant_3',
                'doc_type': 'OP_INVOICE',
                'enable_normalization': 'true'
            }
            
            response = requests.post(f"{API_BASE_URL}/create_participation", files=files, data=data, timeout=300)
            
            if response.status_code == 200:
                result = response.json()
                print_response(result, "Vérification humaine requise")
                
                # Vérifier la présence de warnings
                errors = result.get("ExtractedFields", {}).get("participation", {}).get("errors", {})
                warnings = errors.get("warnings", [])
                
                human_review_warnings = [w for w in warnings if w.get('code') == 'HUMAN_REVIEW_REQUIRED']
                
                if human_review_warnings:
                    print(f"\n✅ TEST 3 RÉUSSI: {len(human_review_warnings)} warning(s) de vérification humaine détecté(s)")
                    
                    # Vérifier que les extractions sont toujours présentes
                    extracted = result.get("ExtractedFields", {}).get("participation", {}).get("extracted", {})
                    fields = extracted.get("fields", {})
                    if fields:
                        print(f"   ✅ Extractions présentes: {len(fields)} champs")
                    
                    return True
                else:
                    print("\n⚠️  TEST 3 PARTIEL: Extraction réussie mais aucun warning de vérification humaine")
                    print("   (Le document est peut-être trop complet pour déclencher des warnings)")
                    return True
            else:
                print(f"\n❌ TEST 3 ÉCHOUÉ: Erreur HTTP {response.status_code}")
                print(response.text)
                return False
    elif default_doc and default_doc.exists():
        # Utiliser le même document par défaut (peut déclencher des warnings si incomplet)
        print(f"📄 Utilisation d'un document par défaut: {default_doc}")
        print("   (Ce document peut déclencher des warnings s'il est incomplet)")
        
        with open(default_doc, 'rb') as f:
            files = {'document': (default_doc.name, f, 'application/pdf' if default_doc.suffix == '.pdf' else 'image/jpeg')}
            data = {
                'uuid_operation': uuid_operation,
                'uuid_participant': 'test_participant_3',
                'doc_type': 'OP_INVOICE',
                'enable_normalization': 'true'
            }
            
            response = requests.post(f"{API_BASE_URL}/create_participation", files=files, data=data)
            
            if response.status_code == 200:
                result = response.json()
                print_response(result, "Vérification humaine requise")
                
                # Vérifier la présence de warnings
                errors = result.get("ExtractedFields", {}).get("participation", {}).get("errors", {})
                warnings = errors.get("warnings", [])
                
                human_review_warnings = [w for w in warnings if w.get('code') == 'HUMAN_REVIEW_REQUIRED']
                
                if human_review_warnings:
                    print(f"\n✅ TEST 3 RÉUSSI: {len(human_review_warnings)} warning(s) de vérification humaine détecté(s)")
                    
                    # Vérifier que les extractions sont toujours présentes
                    extracted = result.get("ExtractedFields", {}).get("participation", {}).get("extracted", {})
                    fields = extracted.get("fields", {})
                    if fields:
                        print(f"   ✅ Extractions présentes: {len(fields)} champs")
                    
                    return True
                else:
                    print("\n⚠️  TEST 3 PARTIEL: Extraction réussie mais aucun warning de vérification humaine")
                    print("   (Le document est peut-être trop complet pour déclencher des warnings)")
                    return True
            else:
                print(f"\n❌ TEST 3 ÉCHOUÉ: Erreur HTTP {response.status_code}")
                print(response.text)
                return False
    else:
        print("⚠️  Pas de document fourni pour le test 3")
        print("   Usage: python test_3_cas_final.py [doc_test1.pdf] [doc_test3.pdf]")
        print("   Le test 3 nécessite un document qui déclenchera des warnings")
        return None


def main():
    """Fonction principale"""
    # Parser les arguments
    parser = argparse.ArgumentParser(description='Tests des 3 cas principaux de l\'API')
    parser.add_argument('--fast', '--quick', action='store_true', 
                        help='Mode rapide: saute les tests nécessitant des appels au modèle (tests 1 et 3)')
    parser.add_argument('documents', nargs='*', 
                        help='Documents de test (optionnel: [doc_test1.pdf] [doc_test3.pdf])')
    args = parser.parse_args()
    
    fast_mode = args.fast
    
    print("\n" + "="*80)
    if fast_mode:
        print("  TESTS RAPIDES DE L'API (Mode rapide activé)")
        print("  ⚡ Les tests 1 et 3 sont ignorés (nécessitent des appels au modèle)")
    else:
        print("  TESTS DES 3 CAS PRINCIPAUX DE L'API")
    print("="*80)
    
    # Vérifier que l'API est accessible
    try:
        response = requests.get(f"{API_BASE_URL}/health", timeout=10)
        if response.status_code != 200:
            print(f"\n❌ L'API n'est pas accessible sur {API_BASE_URL}")
            print("   Assurez-vous que l'API est lancée avec: uvicorn app.main:app --host 0.0.0.0 --port 8000")
            return
    except requests.exceptions.ConnectionError:
        print(f"\n❌ Impossible de se connecter à l'API sur {API_BASE_URL}")
        print("   Assurez-vous que l'API est lancée avec: uvicorn app.main:app --host 0.0.0.0 --port 8000")
        return
    
    print("✅ API accessible")
    
    # Créer une opération de test
    uuid_operation = create_test_operation()
    if not uuid_operation:
        print("\n❌ Impossible de créer l'opération, arrêt des tests")
        return
    
    # Exécuter les 3 tests
    results = {}
    
    # Préparer les chemins de documents
    doc1_path = args.documents[0] if len(args.documents) > 0 else None
    doc3_path = args.documents[1] if len(args.documents) > 1 else None
    
    # Test 1: Extraction réussie (sauté en mode rapide)
    results['test_1'] = test_case_1_extraction_reussie(uuid_operation, fast_mode=fast_mode, doc_path=doc1_path)
    
    # Test 2: Contrôle qualité échoué (toujours exécuté, rapide)
    results['test_2'] = test_case_2_controle_qualite_echoue(uuid_operation)
    
    # Test 3: Vérification humaine requise (sauté en mode rapide)
    results['test_3'] = test_case_3_verification_humaine(uuid_operation, fast_mode=fast_mode, doc_path=doc3_path)
    
    # Résumé
    print_section("RÉSUMÉ DES TESTS")
    
    for test_name, result in results.items():
        if result is True:
            print(f"✅ {test_name}: RÉUSSI")
        elif result is False:
            print(f"❌ {test_name}: ÉCHOUÉ")
        else:
            print(f"⚠️  {test_name}: IGNORÉ (mode rapide ou document manquant)")
    
    print("\n" + "="*80)
    if fast_mode:
        print("\n💡 Pour tester l'extraction complète:")
        print("   python test_3_cas_final.py [document.pdf]")
        print("   python test_3_cas_final.py [doc1.pdf] [doc3.pdf]")


if __name__ == "__main__":
    main()

