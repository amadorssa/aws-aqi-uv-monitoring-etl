# ==========================================
# S3
# ==========================================

resource "aws_s3_bucket" "curated_bucket" {
  bucket        = "env-monitoring-curated-topicos"
  force_destroy = true
}

# ==========================================
# LAMBDAS
# ==========================================

resource "aws_lambda_function" "transformer" {
  filename      = "transform_lambda.zip"
  function_name = "EnvMonitor-Transform"
  role          = data.aws_iam_role.lab_role.arn
  handler       = "lambda_function.lambda_handler"
  runtime       = "python3.12"
  timeout       = 30

  environment {
    variables = {
      RAW_BUCKET     = aws_s3_bucket.raw_bucket.id
      CURATED_BUCKET = aws_s3_bucket.curated_bucket.id
    }
  }
}

# --- TRIGGER S3 (RAW -> LAMBDA) ---
resource "aws_lambda_permission" "allow_s3_transform" {
  statement_id  = "AllowExecutionFromS3Raw"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.transformer.function_name
  principal     = "s3.amazonaws.com"
  source_arn    = aws_s3_bucket.raw_bucket.arn
}

resource "aws_s3_bucket_notification" "raw_bucket_notification" {
  bucket = aws_s3_bucket.raw_bucket.id

  lambda_function {
    lambda_function_arn = aws_lambda_function.transformer.arn
    events              = ["s3:ObjectCreated:*"]
    filter_suffix       = ".json"
  }

  depends_on = [aws_lambda_permission.allow_s3_transform]
}