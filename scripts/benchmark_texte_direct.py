import sys, time, json
sys.path.insert(0, 'scripts'); sys.path.insert(0, '.')
import benchmark_texte_methodes as b
import httpx
m, t = 'llama3.2:3b', 48
P = (b.PROMPTS*3)[:20]
t0 = time.monotonic(); b.acquerir(); attente = time.monotonic() - t0
with httpx.Client(timeout=600) as c:
    b.appel_ollama(c, m, P[0], t)
    t1 = time.monotonic(); [b.appel_ollama(c, m, p, t) for p in P]; boucle = time.monotonic() - t1
    cycles = []
    b.verrou('release', b.SESSION)
    for _ in range(3):
        t2 = time.monotonic(); b.acquerir(); w = time.monotonic() - t2
        t3 = time.monotonic(); b.appel_ollama(c, m, P[1], t); g = time.monotonic() - t3
        b.verrou('release', b.SESSION); cycles.append((round(w,1), round(g,2)))
httpx.post(b.OLLAMA+'/api/generate', json=dict(model=m, keep_alive=0), timeout=30)
print(json.dumps(dict(attente_jeton_s=round(attente,1), boucle_20_s=round(boucle,2), par_appel_s=round(boucle/20,3), cycles_attente_appel=cycles)))
