import os
import json
import logging
import csv
import io
import urllib.parse
from typing import Dict, List, Optional
import boto3


# === CONFIGURACIÓN ===
logger = logging.getLogger()
logger.setLevel(logging.INFO)

s3 = boto3.client("s3")

try:
    RAW_BUCKET = os.environ["RAW_BUCKET"]
    CURATED_BUCKET = os.environ["CURATED_BUCKET"]
except KeyError as e:
    logger.error(f"No se encontró la variable de entorno: {e}")
    raise

def lambda_handler(event, context):
    results: List[Dict] = []
    errors: List[Dict] = []
    
    for record in event.get("Records", []):
        try:        
            result = process_record(record)
            if result:
                results.append(result)
        except Exception as e:
            logger.exception("Error procesando registro de S3")
            key = record.get("s3", {}).get("object", {}).get("key", "UNKNOWN")
            errors.append({"key": key, "error": str(e)})

    return {
        "statusCode": 200 if not errors else 207,
        "processed_count": len(results),
        "error_count": len(errors),
        "results": results,
        "errors": errors,
    }

def process_record(record: Dict) -> Optional[Dict]:
    event_bucket = record["s3"]["bucket"]["name"]
    raw_key = record["s3"]["object"]["key"]
    key = urllib.parse.unquote_plus(raw_key)

    if event_bucket != RAW_BUCKET:
        raise ValueError(
            f"Evento de bucket no autorizado: {event_bucket}. "
            f"Se esperaba: {RAW_BUCKET}"
        )

    if "type=current" in key:
        data_type = "current"
    elif "type=forecast" in key:
        data_type = "forecast"
    else:
        logger.warning(f"Estructura de ruta desconocida: {key}")
        return None

    logger.info(f"Procesando objeto RAW: s3://{RAW_BUCKET}/{key}")

    # Extracción de Source ID
    # Busca explícitamente el segmento que empieza con source_id=
    parts = key.split("/")
    source_part = next((p for p in parts if p.startswith("source_id=")), None)
    if not source_part:
        raise ValueError(f"No se encontró source_id en la key: {key}")
    source_id = source_part.split("=", 1)[1]

    obj = s3.get_object(Bucket=RAW_BUCKET, Key=key)
    payload = json.loads(obj["Body"].read())
    rows: List[Dict] = []

    if data_type == "current":
        curr = payload.get("current")
        if not curr:
            raise ValueError("JSON sin bloque 'current' para type=current")
        rows.append({
            "source_id": source_id,
            "timestamp": curr.get("time"),
            "record_type": "current",
            "european_aqi": curr.get("european_aqi"),
            "uv_index": curr.get("uv_index"),
        })
            
    elif data_type == "forecast":
        hourly = payload.get("hourly")
        if not hourly:
            raise ValueError("JSON sin bloque 'hourly' para type=forecast")
        hourly_times = hourly.get("time", [])
        hourly_aqi = hourly.get("european_aqi", [])
        hourly_uv = hourly.get("uv_index", [])
        for t, aqi, uvi in zip(hourly_times, hourly_aqi, hourly_uv):
            rows.append({
                "source_id": source_id,
                "timestamp": t,
                "record_type": "forecast",
                "european_aqi": aqi,
                "uv_index": uvi,
            })

    if not rows:
        raise ValueError("No se generaron filas a partir del JSON")

    # Reemplazo seguro: Solo al inicio de la cadena si usas una estructura fija
    # O simplemente reemplazamos la carpeta raíz conocida
    curated_key = key.replace("raw/", "curated/", 1)
    curated_key = os.path.splitext(curated_key)[0] + ".csv"

    # Escribir CSV
    buffer = io.StringIO()
    fieldnames = ["source_id", "timestamp", "record_type", "european_aqi", "uv_index"]
    writer = csv.DictWriter(buffer, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(rows)

    s3.put_object(
        Bucket=CURATED_BUCKET,
        Key=curated_key,
        Body=buffer.getvalue().encode("utf-8"),
        ContentType="text/csv"
    )
    
    return {"key": curated_key,
            "rows": len(rows)}