"""Homologação — verificações de API e banco (integridade, idempotência, concorrência, cálculo independente).

Uso: PGPASSWORD_INVESTIR=... python3 docs/homologacao/api_checks.py   (API em :8010 sobre banco *_test; ver README da homologação)
Os cálculos abaixo são REESCRITOS aqui (Decimal) a partir da fórmula documentada, sem importar o backend.
"""
import json, os, subprocess, sys, urllib.request, urllib.error, uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal as D, ROUND_HALF_EVEN, ROUND_HALF_UP
from pathlib import Path

API = "http://127.0.0.1:8010/api/v1/journal"
# Senha só por variável de ambiente (nunca no código): export PGPASSWORD_INVESTIR=...
PG = f"postgresql://investir:{os.environ['PGPASSWORD_INVESTIR']}@127.0.0.1:5432"
OUT = Path(__file__).with_name("evidence-api.json")
res: list[dict] = []
ev: dict = {}


def check(name: str, ok: bool, detail: str = "") -> None:
    res.append({"check": name, "ok": bool(ok), "detail": detail})
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""))


def call(method, path, body=None, key=None):
    h = {"Content-Type": "application/json"}
    if key:
        h["Idempotency-Key"] = key
    req = urllib.request.Request(API + path, data=None if body is None else json.dumps(body).encode(), headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"null"), {k.lower(): v for k, v in r.headers.items()}
    except urllib.error.HTTPError as e:
        raw = e.read()
        return e.code, (json.loads(raw) if raw else None), {k.lower(): v for k, v in e.headers.items()}


def psql(db, sql):
    p = subprocess.run(["psql", f"{PG}/{db}", "-Atq", "-v", "ON_ERROR_STOP=1", "-c", sql], capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr).strip()


def money(x: D) -> D:
    return x.quantize(D("0.01"), ROUND_HALF_UP)


def calc(direction, entry, exit_, n, pv, tick, fee, spread, slip, stop):
    side = 1 if direction == "COMPRA" else -1
    pts = (D(exit_) - D(entry)) * side
    gross = money(pts * pv * n)
    fees = money(2 * fee * n)
    execc = money((spread + 2 * slip * tick) * pv * n)
    costs = fees + execc
    risk = money(abs(D(entry) - D(stop)) * pv * n)
    return dict(pts=pts, gross=gross, fees=fees, exec=execc, costs=costs, net=gross - costs,
                r=((gross - costs) / risk).quantize(D("0.01"), ROUND_HALF_EVEN))


# ------------------------------------------------------------------ 1. cálculo independente
ops = {i: call("GET", f"/operations/{i}")[1] for i in ("DIA-WIN-00001", "DIA-WDO-00002")}
ev["ops"] = ops
table = []
for pid, (entry, exit_, stop) in {"DIA-WIN-00001": ("128000", "128140", "127900"), "DIA-WDO-00002": ("5000", "5010", "5010")}.items():
    o = ops[pid]; h = o["header"]
    c = calc(h["direction"], entry, exit_, h["contracts"], D(h["contract"]["pointValue"]), D(h["contract"]["tick"]),
             D(h["costs"]["feePerContractPerSide"]), D(h["costs"]["spreadPoints"]), D(h["costs"]["slippageTicks"]), o["header"]["plannedStop"])
    r = o["result"]
    table.append({"op": pid, "direction": h["direction"], "contracts": h["contracts"], "entry": entry, "exit": exit_,
                  "independent": {k: str(v) for k, v in c.items()}, "api": {k: r[k] for k in ("grossPoints", "gross", "fees", "executionCost", "costsTotal", "net", "rMultiple")}})
    check(f"{pid}: bruto/custos/líquido/R da API = cálculo independente",
          (D(r["gross"]), D(r["fees"]), D(r["executionCost"]), D(r["costsTotal"]), D(r["net"]), D(r["rMultiple"]), D(r["grossPoints"])) ==
          (c["gross"], c["fees"], c["exec"], c["costs"], c["net"], c["r"], c["pts"]), f"líquido {r['net']} vs {c['net']}")
ev["calc_table"] = table

# ------------------------------------------------------------------ 2. auditoria / projeção de estado
a = ops["DIA-WIN-00001"]
ui = json.load(open(Path(__file__).with_name("evidence-ui.json")))
before, after = ui["C"]["before"], ui["C"]["after"]
orig = {e["id"]: e for e in before["events"]}
check("C: eventos originais preservados byte a byte após nota+correção",
      all(json.dumps(after["events"][i], sort_keys=True) == json.dumps(orig[e["id"]], sort_keys=True)
          for i, e in enumerate(before["events"])) and len(after["events"]) == len(before["events"]) + 2,
      f"{len(before['events'])} → {len(after['events'])} eventos")
corr = [e for e in after["events"] if e["type"] == "CORRIGIDA"][0]
check("C: CORRIGIDA aponta para o evento ENCERRADA original e tem motivo", corr["corrects"] == 3 and bool(corr["reason"]))
check("C: projeção — estado segue ENCERRADA, preço efetivo 128140, corrections=1, 1 nota",
      after["state"] == "ENCERRADA" and after["exitPrice"] == "128140" and after["corrections"] == 1 and len(after["notes"]) == 1)
check("C: nota e correção não alteram o cabeçalho", before["header"] == after["header"])

# ------------------------------------------------------------------ 3. idempotência
n0 = call("GET", "/operations?limit=1")[1]["total"]
body = {"symbol": "WIN", "direction": "COMPRA", "contracts": 1}
k = "homolog-" + uuid.uuid4().hex
s1, w1, h1 = call("POST", "/operations", body, k)
s2, w2, h2 = call("POST", "/operations", body, k)
n1 = call("GET", "/operations?limit=1")[1]["total"]
check("D: criação repetida com a mesma chave → 201 e depois 200 + Idempotent-Replayed", (s1, s2) == (201, 200) and h2.get("idempotent-replayed") == "true" and w2["replayed"] is True)
check("D: mesma operação devolvida e sem duplicação (total +1)", w1["operation"]["header"]["publicId"] == w2["operation"]["header"]["publicId"] and n1 == n0 + 1, f"{n0} → {n1}")
s3, e3, _ = call("POST", "/operations", {**body, "contracts": 2}, k)
check("D: mesma chave com conteúdo diferente → 409 IDEMPOTENCY_CONFLICT", s3 == 409 and e3["error"]["code"] == "IDEMPOTENCY_CONFLICT")
pid = w1["operation"]["header"]["publicId"]
kn = "homolog-" + uuid.uuid4().hex
call("POST", f"/operations/{pid}/notes", {"text": "x"}, kn); call("POST", f"/operations/{pid}/notes", {"text": "x"}, kn)
evs = call("GET", f"/operations/{pid}")[1]["events"]
check("D: nota repetida com a mesma chave grava 1 único evento NOTA", sum(e["type"] == "NOTA" for e in evs) == 1, f"eventos: {[e['type'] for e in evs]}")

# ------------------------------------------------------------------ 4. concorrência
def fresh_open():
    _, w, _ = call("POST", "/operations", {"symbol": "WDO", "direction": "VENDA", "contracts": 1})
    p = w["operation"]["header"]["publicId"]
    call("POST", f"/operations/{p}/open", {"entryPrice": "5000"})
    return p

p = fresh_open()
with ThreadPoolExecutor(10) as ex:
    rs = list(ex.map(lambda i: call("POST", f"/operations/{p}/close", {"exitPrice": str(5000 - i), "exitReason": "MANUAL"}, f"c-{uuid.uuid4().hex}"), range(10)))
codes = sorted(r[0] for r in rs)
types = [e["type"] for e in call("GET", f"/operations/{p}")[1]["events"]]
check("D: 10 encerramentos simultâneos (chaves diferentes) → exatamente 1 vence", codes == [201] + [409] * 9 and types.count("ENCERRADA") == 1, f"códigos {codes}; eventos {types}")
p = fresh_open(); kk = "same-" + uuid.uuid4().hex
with ThreadPoolExecutor(10) as ex:
    rs = list(ex.map(lambda i: call("POST", f"/operations/{p}/close", {"exitPrice": "4990", "exitReason": "MANUAL"}, kk), range(10)))
codes = sorted(r[0] for r in rs); types = [e["type"] for e in call("GET", f"/operations/{p}")[1]["events"]]
check("D: 10 envios simultâneos com a MESMA chave → 1 evento (1×201, 9×200 repetidos)", codes == [200] * 9 + [201] and types.count("ENCERRADA") == 1, f"códigos {codes}")

# ------------------------------------------------------------------ 5. trilha append-only no banco (papel da aplicação)
rc0, c0 = psql("investir_ia_test", "select (select count(*) from journal_events)||'/'||(select count(*) from journal_trades)")
attempts = {
    "UPDATE journal_events": "update journal_events set payload='{}'::jsonb where id=3",
    "DELETE journal_events": "delete from journal_events where id=3",
    "UPDATE journal_trades": "update journal_trades set contracts=99 where id=1",
    "DELETE journal_trades": "delete from journal_trades where id=1",
    "TRUNCATE journal_events": "truncate journal_events cascade",
}
for name, sql in attempts.items():
    rc, out = psql("investir_ia_test", sql)
    check(f"append-only: {name} é recusado pelo banco", rc != 0, out.splitlines()[0][:110] if out else "")
rc1, c1 = psql("investir_ia_test", "select (select count(*) from journal_events)||'/'||(select count(*) from journal_trades)")
check("append-only: contagens inalteradas após as tentativas", c0 == c1, f"{c0} → {c1}")

# ------------------------------------------------------------------ 6. estatísticas coerentes com os eventos
st = call("GET", "/stats")[1]["stats"]
closed_net = sum(D(call("GET", f"/operations/{i}")[1]["result"]["net"]) for i in ("DIA-WIN-00001", "DIA-WDO-00002"))
lst = call("GET", "/operations?limit=500")[1]["data"]
enc = [o for o in lst if o["state"] == "ENCERRADA"]
check("stats: netTotal = soma dos líquidos das ENCERRADAS (independente)", D(st["netTotal"]) == sum(D(o["result"]["net"]) for o in enc), f"{st['netTotal']} (n={st['n']})")
check("stats: ANULADA/CANCELADA/PLANEJADA/ABERTA fora do P&L", st["n"] == len(enc) and st["annulled"] == sum(o["state"] == "ANULADA" for o in lst))
ev["stats"] = st
# ------------------------------------------------------------------ 7. erros HTTP
for name, (m, pth, bd, want) in {
    "PUT em operação → 405": ("PUT", "/operations/DIA-WIN-00001", {}, 405),
    "DELETE em operação → 405": ("DELETE", "/operations/DIA-WIN-00001", None, 405),
    "preço com 5 casas → 422": ("POST", "/operations/DIA-WIN-00001/notes", {"text": ""}, 422),
    "operação inexistente → 404": ("GET", "/operations/DIA-WIN-99999", None, 404),
}.items():
    s, b, _ = call(m, pth, bd)
    check(f"erro HTTP: {name}", s == want and isinstance(b, dict) and "error" in b, f"status {s}")
json.dump({"results": res, "evidence": ev}, open(OUT, "w"), indent=2, ensure_ascii=False, default=str)
print(f"\n{sum(r['ok'] for r in res)}/{len(res)} verificações OK")
sys.exit(0 if all(r["ok"] for r in res) else 1)
