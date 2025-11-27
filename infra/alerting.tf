# ==========================================
# DYNAMODB
# ==========================================

resource "aws_dynamodb_table" "alert_state" {
  name         = "airq_alert_state"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "metric_id"

  attribute {
    name = "metric_id"
    type = "S"
  }
}

# ==========================================
# SNS
# ==========================================

resource "aws_sns_topic" "alerts_topic" {
  name = "env-alerts-topic"
}

resource "aws_sns_topic_subscription" "email_sub" {
  topic_arn = aws_sns_topic.alerts_topic.arn
  protocol  = "email"
  endpoint  = "correo@ejemplo.com" # CARMBIAR
}

# ==========================================
# LAMBDA
# ==========================================

resource "aws_lambda_function" "alert" {
  filename      = "alert_lambda.zip"
  function_name = "EnvMonitor-AlertState"
  role          = data.aws_iam_role.lab_role.arn
  handler       = "lambda_function.lambda_handler"
  runtime       = "python3.12"
  timeout       = 15

  environment {
    variables = {
      ALERT_TABLE    = aws_dynamodb_table.alert_state.name
      CURATED_BUCKET = aws_s3_bucket.curated_bucket.id
      SNS_TOPIC_ARN  = aws_sns_topic.alerts_topic.arn
    }
  }
}

# --- TRIGGER S3 (CURATED -> LAMBDA) ---
resource "aws_lambda_permission" "allow_s3_alert" {
  statement_id  = "AllowExecutionFromS3Curated"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.alert.function_name
  principal     = "s3.amazonaws.com"
  source_arn    = aws_s3_bucket.curated_bucket.arn
}

resource "aws_s3_bucket_notification" "curated_bucket_notification" {
  bucket = aws_s3_bucket.curated_bucket.id

  lambda_function {
    lambda_function_arn = aws_lambda_function.alert.arn
    events              = ["s3:ObjectCreated:*"]
    filter_prefix       = "curated/"
    filter_suffix       = ".csv"
  }

  depends_on = [aws_lambda_permission.allow_s3_alert]
}