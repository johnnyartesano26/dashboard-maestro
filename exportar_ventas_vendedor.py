#!/usr/bin/env python3
"""Genera data/ventas_por_vendedor.json cruzando el Google Sheet de pedidos
(columna U = responsable, columna AA = facturado) con los totales de Alegra.

Flujo:
  1. Descarga el Google Sheet (formulario de pedidos) como CSV.
  2. Extrae de cada fila: fecha (col A), responsable (col U) y el ID de Alegra
     que aparece en "Facturado NNNN" (col AA).
  3. Descarga todas las facturas de Alegra (id -> total) para cruzar montos.
  4. Agrega el total por vendedor y mes.
"""
import csv
import io
import json
import os
import re
import time

import requests

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(SCRIPT_DIR, "data")
os.makedirs(DATA_DIR, exist_ok=True)

SHEET_URL = (
    "https://docs.google.com/spreadsheets/d/1hBicxCSwnZpreEPmru_ZScZQjuHPXcRQBiWatC8AC1Q"
    "/gviz/tq?tqx=out:csv"
)
AUTH = (
    os.environ.get("ALEGRA_EMAIL", ""),
    os.environ.get("ALEGRA_TOKEN", os.environ.get("ALEGRA_API_KEY", "")),
)
BASE = "https://api.alegra.com/api/v1/invoices"
LIMIT = 30
SLEEP = 0.7

VENDEDORES = ["Mauricio", "Johnny"]
FACTURADO_RE = re.compile(r"Facturado\s+(\d+)")


def fetch_sheet():
    r = requests.get(SHEET_URL, timeout=60)
    r.raise_for_status()
    return list(csv.reader(io.StringIO(r.text)))


def fetch_invoice_totals():
    """Descarga todas las facturas de Alegra y devuelve {id: total}."""
    totals = {}
    start = 0
    page = 0
    while True:
        for intento in range(3):
            try:
                r = requests.get(
                    BASE, auth=AUTH,
                    params={
                        "start": start, "limit": LIMIT,
                        "order_direction": "ASC", "order_field": "id",
                    },
                    timeout=30,
                )
                r.raise_for_status()
                break
            except requests.exceptions.RequestException:
                if intento == 2:
                    raise
                time.sleep(5)
        data = r.json()
        items = data if isinstance(data, list) else data.get("data", [])
        if not items:
            break
        for inv in items:
            totals[str(inv.get("id", ""))] = int(inv.get("total", 0) or 0)
        page += 1
        print(f"  Alegra pag {page:3d} start={start:4d} -> {len(items)} items", flush=True)
        if len(items) < LIMIT:
            break
        start += LIMIT
        time.sleep(SLEEP)
    return totals


def main():
    print("📥 Descargando Google Sheet de pedidos...", flush=True)
    rows = fetch_sheet()
    if len(rows) < 2:
        print("❌ Sheet vacío o sin filas de datos.", flush=True)
        raise SystemExit(1)

    print(f"📥 Descargando facturas de Alegra para cruzar montos...", flush=True)
    invoice_totals = fetch_invoice_totals()
    print(f"   {len(invoice_totals)} facturas mapeadas (id -> total)", flush=True)

    # Extraer pedidos facturados del sheet
    pedidos = []
    for row in rows[1:]:
        if len(row) < 27:
            continue
        fecha = (row[0] or "").strip()
        responsable = (row[20] or "").strip()
        facturado = (row[26] or "").strip()
        m = FACTURADO_RE.search(facturado)
        if not m:
            continue
        invoice_id = m.group(1)
        total = invoice_totals.get(invoice_id)
        if total is None:
            continue
        try:
            d, mes, anio = fecha.split(" ")[0].split("/")
        except ValueError:
            continue
        try:
            mes_key = f"{anio}-{int(mes):02d}"
        except ValueError:
            continue
        if responsable not in VENDEDORES:
            continue
        pedidos.append({"mes": mes_key, "vendedor": responsable, "total": total})

    # Agregar por mes y vendedor
    meses = {}
    for p in pedidos:
        meses.setdefault(p["mes"], {v: 0 for v in VENDEDORES})
        meses[p["mes"]][p["vendedor"]] += p["total"]

    por_mes = {}
    for m in sorted(meses):
        entry = dict(meses[m])
        entry["total"] = sum(entry[v] for v in VENDEDORES)
        por_mes[m] = entry

    totales = {v: sum(meses[m][v] for m in meses) for v in VENDEDORES}
    totales["total"] = sum(totales[v] for v in VENDEDORES)

    salida = {
        "generado": time.strftime("%Y-%m-%d %H:%M:%S"),
        "vendedores": VENDEDORES,
        "meses": sorted(meses),
        "por_mes": por_mes,
        "totales": totales,
    }

    ruta = os.path.join(DATA_DIR, "ventas_por_vendedor.json")
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(salida, f, ensure_ascii=False, indent=2)
    print(
        f"✅ ventas_por_vendedor.json: {len(meses)} meses, "
        f"total ${totales['total']:,} COP",
        flush=True,
    )


if __name__ == "__main__":
    main()
