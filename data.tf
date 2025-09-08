data "template_file" "lambda_iam_role_policy" {
  template = file(
    "${path.module}/templates/lambda-iam-role-policy.template",
  )
}

data "archive_file" "lambda" {
  type        = "zip"
  source_dir  = dirname("${path.module}/lambda-code/")
  output_path = "rds-auth-lambda.zip"
}

data "aws_cloudwatch_event_bus" "bus" {
  name = "default"
}