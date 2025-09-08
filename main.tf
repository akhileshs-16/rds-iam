## Lambda
resource "aws_lambda_function" "lambda" {
  filename         = data.archive_file.lambda.output_path
  function_name    = join("-", compact([var.project_prefix != null ? var.project_prefix : "", "rds-auth"]))
  role             = aws_iam_role.lambda.arn
  handler          = "lambda_function.lambda_handler"
  source_code_hash = data.archive_file.lambda.output_base64sha256
  runtime          = "python3.13"
  timeout          = "60"
  vpc_config {
    security_group_ids = var.security_group_ids
    subnet_ids         = var.subnet_ids
  }
  environment {
    variables = {
      "clusters" : "{}",   #format: {'cluster1_alias':'cluster1_name'}
      "dbList" : "{}",     #format: {'cluster1_alias':{'Env1':['table1','table2'],'Env2':['table2','table3']}}
      "secrets_arn" : "{}" #format: {'cluster1_alias':'secret name/arn'}
    }
  }
  lifecycle {
    ignore_changes = [ environment ]
  }
}

resource "aws_lambda_function_event_invoke_config" "lambda_config" {
  function_name          = aws_lambda_function.lambda.function_name
  maximum_retry_attempts = 0
}


resource "aws_lambda_permission" "allow_cloudwatch" {
  statement_id  = "AllowExecutionFromCloudWatch"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.lambda.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.rds_auth.arn
}

## Event Rule
# Relay event trigger to required region
resource "aws_cloudwatch_event_rule" "region_redirect" {
  name        = join("-", compact([var.project_prefix != null ? var.project_prefix : "", "iam-events"]))
  description = "get users and db details"

  event_pattern = <<EOF
{
  "source": ["aws.iam"],
  "detail": {
    "eventSource": ["iam.amazonaws.com"],
    "eventName": ["AddUserToGroup", "RemoveUserFromGroup"],
    "requestParameters": {
      "groupName": [{
        "wildcard": "*-db-*"
      }]
    }
  }
}
EOF
  provider      = aws.useast1
}

resource "aws_cloudwatch_event_target" "redirect" {
  provider  = aws.useast1
  rule      = aws_cloudwatch_event_rule.region_redirect.name
  target_id = "SendToEventBus"
  arn       = data.aws_cloudwatch_event_bus.bus.arn
  role_arn  = aws_iam_role.event_redirect_role.arn
}

# Trigger Lambda Function to configure rds user
resource "aws_cloudwatch_event_rule" "rds_auth" {
  name        = join("-", compact([var.project_prefix != null ? var.project_prefix : "", "rds-auth"]))
  description = "get users and db details"

  event_pattern = <<EOF
{
  "source": ["aws.iam"],
  "detail": {
    "eventSource": ["iam.amazonaws.com"],
    "eventName": ["AddUserToGroup", "RemoveUserFromGroup"],
    "requestParameters": {
      "groupName": [{
        "wildcard": "*-db-*"
      }]
    }
  }
}
EOF
}

resource "aws_cloudwatch_event_target" "lambda" {
  rule      = aws_cloudwatch_event_rule.rds_auth.name
  target_id = "SendToLambda"
  arn       = aws_lambda_function.lambda.arn
}
