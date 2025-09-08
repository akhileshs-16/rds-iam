
resource "aws_iam_role" "lambda" {
  name               = join("-", compact([var.project_prefix != null ? var.project_prefix : "", "rds-auth-lambda-role"]))
  assume_role_policy = <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Action": "sts:AssumeRole",
      "Principal": {
        "Service": "lambda.amazonaws.com"
      },
      "Effect": "Allow",
      "Sid": ""
    }
  ]
}
EOF
}


resource "aws_iam_role_policy" "lambda-iam-role-policy" {
  name   = join("-", compact([var.project_prefix != null ? var.project_prefix : "", "rds-auth", "policy"]))
  role   = aws_iam_role.lambda.name
  policy = data.template_file.lambda_iam_role_policy.rendered
}


resource "aws_iam_policy" "rds_db_connect_policy" {
  name        = "rds-db-connect-policy"
  path        = "/"
  description = "IAM policy for RDS DB connect"

  policy = <<EOF
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Action": [
                "rds-db:connect"
            ],
            "Resource": "*"
        }
    ]
}
EOF
}

resource "aws_iam_role" "event_redirect_role" {
  name               = "${var.project_prefix}-redirect-role"
  assume_role_policy = <<EOF
  {
    "Version": "2012-10-17",
    "Statement": [
        {
            "Sid": "TrustEventBridgeService",
            "Effect": "Allow",
            "Principal": {
                "Service": "events.amazonaws.com"
            },
            "Action": "sts:AssumeRole"
        }
    ]
  }
  EOF
}

resource "aws_iam_policy" "redirect_policy" {
  name        = "redirect-event-rule-policy"
  path        = "/"
  description = "IAM policy to redirect rule to another region"

  policy = <<EOF
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Sid": "ActionsForResource",
            "Effect": "Allow",
            "Action": [
                "events:PutEvents"
            ],
            "Resource": "*"
        }
    ]
}
EOF
}

resource "aws_iam_role_policy_attachment" "redirect_policy_attach" {
  role       = aws_iam_role.event_redirect_role.name
  policy_arn = aws_iam_policy.redirect_policy.arn
}
