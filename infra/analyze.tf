# ==========================================
# ATHENA (S3 & DYNAMODB)
# ==========================================

resource "aws_athena_workgroup" "env_workgroup" {
  name = "env_monitor_workgroup"

  configuration {
    enforce_workgroup_configuration    = true
    publish_cloudwatch_metrics_enabled = true

    result_configuration {
      output_location = "s3://${aws_s3_bucket.raw_bucket.bucket}/athena-results/"
    }
  }
}