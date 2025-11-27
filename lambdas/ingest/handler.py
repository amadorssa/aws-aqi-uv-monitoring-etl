import os
import json
import logging
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Dict, List
import boto3


# === CONFIGURACIÓN GLOBAL ===
logger = logging.getLogger()
logger.setLevel(logging.INFO)

OPENMETEO_BASE_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
REQUEST_TIMEOUT = 10
FORECAST_DAYS = 1

dynamodb = boto3.resource("dynamodb")
s3 = boto3.client("s3")

try:
    RAW_BUCKET = os.environ["RAW_BUCKET"]
    INGEST_TABLE = os.environ["INGEST_TABLE"]
    INGEST_MODE = os.environ["INGEST_MODE"]
except KeyError as e:
    logger.error(f"No se encontró la variable de entorno: {e}")
    raise

# Esto permite usar el mismo código para ambas Lambdas: current y forecast
INGEST_MODE = INGEST_MODE.lower()
if INGEST_MODE not in {"current", "forecast"}:
    raise ValueError(f"INGEST_MODE inválido: {INGEST_MODE}")

def lambda_handler(event, context):
    table = dynamodb.Table(INGEST_TABLE)
    batch_time = datetime.now()

    # 1. Leer configuración de ciudades desde DynamoDB
    try:
        resp = table.scan()
        items = resp.get("Items", [])
    except Exception as e:
        logger.error(f"Error leyendo DynamoDB: {e}")
        raise

    results: List[Dict] = []
    errors: List[Dict] = []

    for item in items:
        if not item.get("enabled", True):
            continue

        source_id = item["source_id"]
        
        try:
            # Procesar cada ciudad
            result = ingest_source(source_id, item, table, batch_time)
            results.append(result)
        except Exception as e:
            logger.error(f"Error procesando {source_id}: {e}")
            errors.append({"source_id": source_id,
                           "error": str(e)})
            
            # Registrar error en DynamoDB
            try:
                error_update_dynamodb(table, source_id, str(e))
            except Exception as ex:
                logger.error(f"Fallo al registrar error en DynamoDB: {ex}")

    return {
        "statusCode": 200 if not errors else 207,
        "ingested_count": len(results),
        "error_count": len(errors),
        "mode": INGEST_MODE,
        "details": results
    }

def ingest_source(source_id: str, item: Dict, table, execution_time: datetime) -> Dict:
    lat = float(item["lat"])
    lon = float(item["lon"])

    # 2. Construir Query Params según el modo
    params = {
        "latitude": lat,
        "longitude": lon,
        "timezone": "auto",
    }
    
    if INGEST_MODE == "current":
        params["current"] = "european_aqi,uv_index"
    else: # forecast
        params["hourly"] = "european_aqi,uv_index"
        params["forecast_days"] = FORECAST_DAYS

    # 3. Llamada a API
    url = f"{OPENMETEO_BASE_URL}?{urllib.parse.urlencode(params)}"

    req = urllib.request.Request(url)
    with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as response:
        if response.status != 200:
            raise Exception(f"API Error {response.status}")
        payload = json.loads(response.read())

    # 4. Validación básica de estructura
    if INGEST_MODE == "current":
        if "current" not in payload: 
            raise Exception("Payload incompleto: falta bloque 'current'")
        data_time = payload["current"]["time"]
    else:
        if "hourly" not in payload: 
            raise Exception("Payload incompleto: falta bloque 'hourly'")
        data_time = execution_time.isoformat()
    
    # 5. Generar Ruta S3
    s3_key = (
        f"raw/source_id={source_id}/type={INGEST_MODE}/"
        f"year={execution_time.year}/"
        f"month={execution_time.month:02d}/"
        f"day={execution_time.day:02d}/"
        f"{int(execution_time.timestamp())}.json"
    )
    
    # 6. Guardar en S3
    s3.put_object(
        Bucket=RAW_BUCKET,
        Key=s3_key,
        Body=json.dumps(payload).encode("utf-8"),
        ContentType="application/json",
    )

    # 7. Actualizar DynamoDB (Éxito)
    success_update_dynamodb(table, source_id, data_time, execution_time, s3_key)

    return {
        "source_id": source_id,
        "status": "SUCCESS",
        "file": s3_key
    }

def success_update_dynamodb(table, source_id, data_time, execution_time, s3_key):
    ts = int(execution_time.timestamp())
    
    if INGEST_MODE == "current":
        update_expr = "SET last_current_data = :dt, last_current_ts = :t, last_status = :s, last_file_current = :k REMOVE last_error, last_error_ts"
        status_val = "SUCCESS_CURRENT"
    else:
        update_expr = "SET last_forecast_data = :dt, last_forecast_ts = :t, last_status = :s, last_file_forecast = :k REMOVE last_error, last_error_ts"
        status_val = "SUCCESS_FORECAST"

    table.update_item(
        Key={"source_id": source_id},
        UpdateExpression=update_expr,
        ExpressionAttributeValues={
            ":dt": data_time,
            ":t": ts,
            ":s": status_val,
            ":k": s3_key,
        },
    )

def error_update_dynamodb(table, source_id, error_msg):
    ts = int(datetime.now().timestamp())
    table.update_item(
        Key={"source_id": source_id},
        UpdateExpression="SET last_status = :s, last_error = :e, last_error_ts = :t",
        ExpressionAttributeValues={
            ":s": f"ERROR_{INGEST_MODE.upper()}",
            ":e": error_msg,
            ":t": ts,
        },
    )