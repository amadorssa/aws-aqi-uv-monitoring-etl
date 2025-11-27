# ==========================================
# S3
# ==========================================

resource "aws_s3_bucket" "raw_bucket" {
  bucket        = "env-monitoring-raw-topicos" 
  force_destroy = true
}

# ==========================================
# DYNAMODB
# ==========================================

resource "aws_dynamodb_table" "ingest_state" {
  name         = "airq_ingest_state"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "source_id"

  attribute {
    name = "source_id"
    type = "S"
  }
}

# ==========================================
# LAMBDAS
# ==========================================
resource "aws_lambda_function" "ingest_current" {
  filename      = "ingest_lambda.zip"
  function_name = "EnvMonitor-Ingest-Current"
  role          = data.aws_iam_role.lab_role.arn
  handler       = "lambda_function.lambda_handler"
  runtime       = "python3.12"
  timeout       = 15

  environment {
    variables = {
      RAW_BUCKET   = aws_s3_bucket.raw_bucket.id
      INGEST_TABLE = aws_dynamodb_table.ingest_state.name
      INGEST_MODE  = "current"
    }
  }
}

resource "aws_lambda_function" "ingest_forecast" {
  filename      = "ingest_lambda.zip"
  function_name = "EnvMonitor-Ingest-Forecast"
  role          = data.aws_iam_role.lab_role.arn
  handler       = "lambda_function.lambda_handler"
  runtime       = "python3.12"
  timeout       = 15

  environment {
    variables = {
      RAW_BUCKET    = aws_s3_bucket.raw_bucket.id
      INGEST_TABLE  = aws_dynamodb_table.ingest_state.name
      INGEST_MODE   = "forecast"
    }
  }
}

# ==========================================
# SCHEDULERS (EVENTBRIDGE)
# ==========================================

resource "aws_cloudwatch_event_rule" "cron_2_hours_current" {
  name                = "Cron2HoursCurrent"
  schedule_expression = "rate(2 hours)"
}

resource "aws_cloudwatch_event_target" "trigger_current" {
  rule      = aws_cloudwatch_event_rule.cron_2_hours_current.name
  target_id = "IngestCurrent"
  arn       = aws_lambda_function.ingest_current.arn
}

resource "aws_lambda_permission" "allow_cloudwatch_current" {
  statement_id  = "AllowExecutionFromCloudWatch"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.ingest_current.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.cron_2_hours_current.arn
}

resource "aws_cloudwatch_event_rule" "cron_00_local_forecast" {
  name                = "Cron00LocalForecast"
  schedule_expression = "cron(0 7 * * ? *)"
}

resource "aws_cloudwatch_event_target" "trigger_forecast" {
  rule      = aws_cloudwatch_event_rule.cron_00_local_forecast.name
  target_id = "IngestForecast"
  arn       = aws_lambda_function.ingest_forecast.arn
}

resource "aws_lambda_permission" "allow_cloudwatch_forecast" {
  statement_id  = "AllowExecutionFromCloudWatch"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.ingest_forecast.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.cron_00_local_forecast.arn
}