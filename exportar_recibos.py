#!/usr/bin/env python3
"""Exporta recibos de caja (ingresos de contado sin factura) desde Alegra.

Consulta el endpoint /payments de Alegra y extrae únicamente los pagos de
tipo `in` que NO están asociados a una factura (sin campo `invoices`), que
son los "recibos de caja" (ventas de contado). Los pagos `in` con `invoices`
son abonos a facturas y ya están contabilizados en el Facturado, por lo que
se excluyen para no duplicar.

Genera data/resumen_recibos.json con el total y el desglose mensual del año
en curso. Corre en su propio workflow (recibos-caja.yml) para no alargar el
workflow diario de facturación.
"""
import json, os, sys, time
import requests
from collections import defaultdict
from datetime import datetime

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(SCRIPT_DIR, "data")
os.makedirs(DATA_DIR, exist_ok=True)

AUTH = (os.environ.get("ALEGRA_EMAIL", ""), os.environ.get("ALEGRA_TOKEN", os.environ.get("ALEGRA_API_KEY", "")))
BASE_PAYMENTS = 'https://api.alegra.com/api/v1/payments'
LIMIT = 30
SLEEP = 1.0  # dentro del rate limit de Alegra

def fetch_recibos():
    """Descarga recibos de caja (type=in sin invoices) del año en curso."""
    recibos = []
    start = 0
    anio = datetime.now().year
    params_base = {
        'start': start, 'limit': LIMIT,
        'order_direction': 'DESC', 'order_field': 'date',
        'from': f"{anio}-01-01", 'to': f"{anio}-12-31",
    }
    while True:
        r = None
        for intento in range(3):
            try:
                r = requests.get(BASE_PAYMENTS, auth=AUTH, params=params_base, timeout=30)
                r.raise_for_status()
                break
            except requests.exceptions.RequestException:
                if intento == 2:
                    raise
                time.sleep(5)
        data = r.json()
        items = data if isinstance(data, list) else data.get('data', [])
        if not items:
            break
        for p in items:
            if p.get('type') != 'in':
                continue
            if p.get('invoices'):
                continue
            recibos.append({
                "id": str(p.get("id", "")),
                "fecha": (p.get("date") or "")[:10],
                "total": int(p.get("amount") or 0),
                "metodo": p.get("paymentMethod", ""),
            })
        if len(items) < LIMIT:
            break
        start += LIMIT
        params_base['start'] = start
        time.sleep(SLEEP)
    return recibos

def generar_resumen_recibos(recibos):
    """Genera data/resumen_recibos.json con los ingresos de contado del año en curso."""
    anio = datetime.now().year
    recibos_anio = [r for r in recibos if r["fecha"].startswith(str(anio))]

    por_mes = defaultdict(lambda: {"total": 0, "count": 0})
    for r in recibos_anio:
        por_mes[r["fecha"][:7]]["total"] += r["total"]
        por_mes[r["fecha"][:7]]["count"] += 1

    total_anual = sum(r["total"] for r in recibos_anio)
    resumen = {
        "generado": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "anio": anio,
        "kpis": {
            "total_recibos": total_anual,
            "num_recibos": len(recibos_anio),
        },
        "por_mes": {k: dict(v) for k, v in sorted(por_mes.items())},
    }

    ruta = os.path.join(DATA_DIR, "resumen_recibos.json")
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(resumen, f, ensure_ascii=False, indent=2)
    print(f"  ✅ resumen_recibos.json: {len(recibos_anio)} recibos, ${total_anual:,} COP", flush=True)

def main():
    print("🧾 Descargando recibos de caja (ingresos de contado)...", flush=True)
    recibos = fetch_recibos()
    generar_resumen_recibos(recibos)
    print("✅ Listo.", flush=True)

if __name__ == "__main__":
    main()
