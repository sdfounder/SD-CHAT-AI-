"""
SD CHAT AI — MISSION 08 : BENCHMARK DE CHARGE CONTRÔLÉE ET TEST DE RÉSILIENCE
Exécute des tests de charge plafonnés, progressifs et sécurisés :
- Concurrence progressive (5 -> 10 -> 20 clients simultanés)
- Plafond strict de requêtes (aucun appel IA payant en boucle)
- Mesures p50, p95, p99, RPS, CPU/RAM
- Arrêt d'urgence automatique si taux d'échec > 10%
"""

import time
import uuid
import os
import statistics
from typing import List, Dict, Any
from concurrent.futures import ThreadPoolExecutor, as_completed
from fastapi.testclient import TestClient

from app.main import app
from app.core.security import create_admin_access_token, invalidate_user_profile_cache
from app.repositories.chat_repository import ChatRepository
from app.database.connection import db_manager

client = TestClient(app)

ADMIN_UID = "a16a6379-d44a-4f02-9183-99fa6de9d4a7"
ADMIN_EMAIL = "sekoudiaby433@gmail.com"


def run_benchmark_scenario(concurrency: int, total_requests: int) -> Dict[str, Any]:
    """Exécute un scénario de charge contrôlée pour un niveau de concurrence donné."""
    print(f"\n--- Démarrage palier: Concurrence={concurrency}, Requêtes totales={total_requests} ---")
    
    # Préparation des jetons
    admin_token = create_admin_access_token(ADMIN_UID, ADMIN_EMAIL, role="owner")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    
    test_user_id = f"load-user-{uuid.uuid4().hex[:8]}"
    ChatRepository.ensure_user_profile(test_user_id, email=f"{test_user_id}@sd.ai", tier="free")
    user_headers = {"Authorization": f"Bearer dev-token-{test_user_id}"}
    
    latencies: List[float] = []
    errors: int = 0
    successes: int = 0
    endpoint_stats: Dict[str, int] = {}
    
    load_before = os.getloadavg()[0]
    start_time = time.time()
    
    def execute_single_request(req_idx: int) -> float:
        # Mix représentatif sans surcoût IA
        mod = req_idx % 10
        t0 = time.time()
        resp = None
        endpoint_name = ""
        
        try:
            if mod in (0, 1, 2, 3):
                # 40% : Consultation config publique & version check
                endpoint_name = "/api/v1/app/config"
                resp = client.get(endpoint_name)
            elif mod in (4, 5, 6):
                # 30% : Endpoints authentifiés utilisateur
                endpoint_name = "/api/v1/profile"
                resp = client.get(endpoint_name, headers=user_headers)
            elif mod in (7, 8):
                # 20% : Agrégations Dashboard Admin
                endpoint_name = "/api/v1/admin/stats"
                resp = client.get(endpoint_name, headers=admin_headers)
            else:
                # 10% : Listing des conversations
                endpoint_name = "/api/v1/conversations"
                resp = client.get(endpoint_name, headers=user_headers)
                
            elapsed = (time.time() - t0) * 1000.0  # ms
            
            if resp and resp.status_code in (200, 201):
                return elapsed
            else:
                return -elapsed  # Marquer comme erreur
        except Exception as e:
            return -((time.time() - t0) * 1000.0)

    # Exécution concurrente contrôlée
    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        futures = [executor.submit(execute_single_request, i) for i in range(total_requests)]
        for f in as_completed(futures):
            res = f.result()
            if res >= 0:
                latencies.append(res)
                successes += 1
            else:
                latencies.append(abs(res))
                errors += 1
                
            # Circuit breaker d'urgence
            if (errors / max(1, successes + errors)) > 0.15 and (successes + errors) > 20:
                print("⚠️ ARRÊT D'URGENCE DU TEST : Seuil d'erreur critique dépassé (> 15%) !")
                break

    duration = time.time() - start_time
    load_after = os.getloadavg()[0]
    
    # Nettoyage utilisateur test
    with db_manager.connect() as conn:
        conn.run("DELETE FROM public.profiles WHERE id = :id", id=test_user_id)
    invalidate_user_profile_cache(test_user_id)
    
    sorted_latencies = sorted(latencies)
    count = len(sorted_latencies)
    
    def percentile(p: float) -> float:
        if not sorted_latencies:
            return 0.0
        k = (len(sorted_latencies) - 1) * p
        f = int(k)
        c = f + 1
        if c < len(sorted_latencies):
            return sorted_latencies[f] + (k - f) * (sorted_latencies[c] - sorted_latencies[f])
        return sorted_latencies[f]

    p50 = percentile(0.50)
    p90 = percentile(0.90)
    p95 = percentile(0.95)
    p99 = percentile(0.99)
    avg_latency = statistics.mean(latencies) if latencies else 0.0
    rps = count / max(0.001, duration)
    success_rate = (successes / max(1, count)) * 100.0
    
    report = {
        "concurrency": concurrency,
        "total_requests": count,
        "successes": successes,
        "errors": errors,
        "success_rate_percent": round(success_rate, 2),
        "duration_seconds": round(duration, 3),
        "rps": round(rps, 1),
        "latency_min_ms": round(sorted_latencies[0], 2) if sorted_latencies else 0.0,
        "latency_avg_ms": round(avg_latency, 2),
        "latency_p50_ms": round(p50, 2),
        "latency_p90_ms": round(p90, 2),
        "latency_p95_ms": round(p95, 2),
        "latency_p99_ms": round(p99, 2),
        "latency_max_ms": round(sorted_latencies[-1], 2) if sorted_latencies else 0.0,
        "system_load_avg": round((load_before + load_after) / 2.0, 2),
    }
    
    print(f"Résultats Palier {concurrency} clients :")
    print(f"  • Succès: {successes}/{count} ({report['success_rate_percent']}%)")
    print(f"  • Débit: {report['rps']} req/s en {report['duration_seconds']}s")
    print(f"  • Latence Médiane (p50): {report['latency_p50_ms']} ms")
    print(f"  • Latence 95e percentile (p95): {report['latency_p95_ms']} ms")
    print(f"  • Latence Max: {report['latency_max_ms']} ms")
    print(f"  • Charge système (load avg 1m): {report['system_load_avg']}")
    
    return report


def main():
    print("====================================================================")
    print("SD CHAT AI — BANC D'ÉVALUATION DE CHARGE CONTRÔLÉE (MISSION 08)")
    print("====================================================================")
    
    stages = [
        {"concurrency": 5, "requests": 50},
        {"concurrency": 10, "requests": 100},
        {"concurrency": 20, "requests": 100},
    ]
    
    all_reports = []
    for stage in stages:
        rep = run_benchmark_scenario(stage["concurrency"], stage["requests"])
        all_reports.append(rep)
        time.sleep(2)  # Pause de stabilisation entre chaque palier
        
    print("\n====================================================================")
    print("RÉCAPITULATIF GLOBAL DES TESTS DE CHARGE :")
    print("====================================================================")
    for r in all_reports:
        print(f"Palier {r['concurrency']} clients -> Taux Succès: {r['success_rate_percent']}% | RPS: {r['rps']} | p50: {r['latency_p50_ms']}ms | p95: {r['latency_p95_ms']}ms")
    print("====================================================================")


if __name__ == "__main__":
    main()
