import os
import json
import boto3
import csv
import logging
import urllib.parse
from datetime import datetime
from typing import Dict, List

# === CONFIGURACIÓN ===
logger = logging.getLogger()
logger.setLevel(logging.INFO)

s3 = boto3.client("s3")
dynamodb = boto3.resource("dynamodb")
sns = boto3.client("sns")

try:
    ALERT_TABLE = os.environ["ALERT_TABLE"]
    CURATED_BUCKET = os.environ["CURATED_BUCKET"]
    SNS_TOPIC_ARN = os.environ["SNS_TOPIC_ARN"]
except KeyError as e:
    logger.error(f"No se encontró la variable de entorno: {e}")
    raise

COOLDOWN_SECONDS = 4 * 3600
UV_THRESHOLD = 8.0
AQI_THRESHOLD = 100.0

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
            # Importante: no re-raise, para seguir con otros registros

    return {
        "statusCode": 200 if not errors else 207,
        "processed_count": len(results),
        "error_count": len(errors),
        "results": results,
        "errors": errors,
    }


def process_record(record: Dict) -> Dict | None:
    event_bucket = record["s3"]["bucket"]["name"]
    raw_key = record["s3"]["object"]["key"]
    key = urllib.parse.unquote_plus(raw_key)

    if event_bucket != CURATED_BUCKET:
        raise ValueError(
            f"Evento de bucket no autorizado: {event_bucket}. "
            f"Se esperaba: {CURATED_BUCKET}"
        )
    
    if not key.endswith('.csv'):
        logger.info(f"Ignorando archivo no-CSV: {key}")
        return None

    if not key.startswith("curated/"):
        logger.info(f"Ignorando archivo fuera de carpeta 'curated/': {key}")
        return None

    logger.info(f"Analizando archivo CURATED: s3://{event_bucket}/{key}")

    # Leer y parsear CSV
    response = s3.get_object(Bucket=event_bucket, Key=key)
    lines = response["Body"].read().decode("utf-8").splitlines()
    csv_reader = csv.DictReader(lines)

    rows = list(csv_reader)
    if not rows:
        logger.warning(f"CSV vacío: {key}")
        return None

    # Todas las filas del archivo comparten el mismo tipo y source_id
    first_row = rows[0]
    record_type = first_row.get("record_type", "unknown")
    source_id = first_row.get("source_id", "unknown")

    if record_type == "current":
        process_current_alert(first_row, source_id)
    elif record_type == "forecast":
        process_forecast_digest(rows, source_id)
    else:
        logger.warning(f"record_type desconocido en {key}: {record_type}")
        return None

    return {
        "curated_key": key,
        "record_type": record_type,
        "source_id": source_id,
    }


def process_current_alert(row: Dict, source_id: str) -> None:
    """Alerta inmediata si se superan umbrales en el dato actual."""
    try:
        uv = float(row.get("uv_index", 0) or 0)
        aqi = float(row.get("european_aqi", 0) or 0)
    except ValueError:
        logger.warning(f"Valores no numéricos en fila current: {row}")
        return

    ts = row.get("timestamp", "")

    # UV alert
    if uv >= UV_THRESHOLD:
        msg = f"☀️ ALERTA UV: Índice actual {uv} es PELIGROSO (>{UV_THRESHOLD})."
        check_and_send(
            metric_id=f"{source_id}#UV_HIGH",
            message_text=msg,
            timestamp_str=ts,
            subject="⚠️ Alerta de radiación UV",
        )

    # AQI alert
    if aqi >= AQI_THRESHOLD:
        msg = f"😷 ALERTA AIRE: Calidad del aire ({aqi}) es MALA (>{AQI_THRESHOLD})."
        check_and_send(
            metric_id=f"{source_id}#AQI_HIGH",
            message_text=msg,
            timestamp_str=ts,
            subject="⚠️ Alerta de calidad del aire",
        )


def process_forecast_digest(rows: List[Dict], source_id: str) -> None:
    """Resumen diario del pronóstico (máximos de UV y AQI)."""
    max_uv = None
    max_uv_time = ""
    max_aqi = None

    for r in rows:
        try:
            uv = float(r.get("uv_index", 0) or 0)
            aqi = float(r.get("european_aqi", 0) or 0)
        except ValueError:
            continue

        if max_uv is None or uv > max_uv:
            max_uv = uv
            max_uv_time = r.get("timestamp", "")

        if max_aqi is None or aqi > max_aqi:
            max_aqi = aqi

    if max_uv is None and max_aqi is None:
        logger.warning(f"No se pudieron calcular máximos para forecast de {source_id}")
        return

    msg = (
        f"📅 Pronóstico para mañana en {source_id}:\n"
        f"- UV Máximo esperado: {max_uv}\n"
        f"- AQI Máximo esperado: {max_aqi}"
    )

    check_and_send(
        metric_id=f"{source_id}#DAILY_FORECAST",
        message_text=msg,
        timestamp_str=datetime.now().isoformat(),
        subject="Pronóstico diario",
        cooldown=20 * 3600,
    )


def check_and_send(
    metric_id: str,
    message_text: str,
    timestamp_str: str,
    subject: str,
    cooldown: int = COOLDOWN_SECONDS,
) -> None:
    """
    Verifica cooldown en DynamoDB y, si corresponde, envía alerta por SNS.
    """
    now_ts = int(datetime.now().timestamp())
    alert_table = dynamodb.Table(ALERT_TABLE)

    # Leer estado previo
    resp = alert_table.get_item(Key={"metric_id": metric_id})
    item = resp.get("Item")

    should_send = False

    if not item:
        should_send = True  # Primera vez
    else:
        last_sent = int(item.get("last_alert_timestamp", 0))
        if (now_ts - last_sent) > cooldown:
            should_send = True  # Ya pasó el tiempo de espera

    if not should_send:
        logger.info(f"Alerta suprimida por cooldown: {metric_id}")
        return

    logger.info(f"Enviando alerta SNS: {metric_id}")

    sns.publish(
        TopicArn=SNS_TOPIC_ARN,
        Subject=subject,
        Message=f"{message_text}\n\nHora del dato: {timestamp_str}",
    )

    # Actualizar estado en DynamoDB
    alert_table.put_item(
        Item={
            "metric_id": metric_id,
            "last_alert_timestamp": now_ts,
            "last_message": message_text,
        }
    )
