# ==========================================
# GLUE CATALOG DATABASE AND CRAWLER
# ==========================================

resource "aws_glue_catalog_database" "env_db" {
  name = "env_monitor_db"
}

resource "aws_glue_crawler" "env_crawler" {
  database_name = aws_glue_catalog_database.env_db.name
  name          = "env-monitoring-crawler"
  role          = data.aws_iam_role.lab_role.arn

  s3_target {
    path = "s3://${aws_s3_bucket.curated_bucket.bucket}/curated/"
  }
  
  schema_change_policy {
    delete_behavior = "LOG"
    update_behavior = "UPDATE_IN_DATABASE"
  }
}