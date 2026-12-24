variable "aws_region" {
  type    = string
  default = "us-east-1"
}

variable "requests_per_second" {
  description = "Hard limit for the whole API. The account allows 10 concurrent Lambdas, shared with other demos."
  type        = number
  default     = 8
}

variable "alert_email" {
  description = "Receives an email when the account's cost before credits passes the budget. Empty disables it."
  type        = string
  default     = ""
}

variable "monthly_budget_usd" {
  type    = number
  default = 10
}
