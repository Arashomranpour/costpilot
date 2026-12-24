output "url" {
  value = "https://${aws_cloudfront_distribution.site.domain_name}"
}

output "site_bucket" {
  value = aws_s3_bucket.site.id
}

output "distribution_id" {
  value = aws_cloudfront_distribution.site.id
}

output "setup_instructions" {
  value = <<-EOT
    Upload the site (from the costpilot folder, after `npm run build` in frontend):
      aws s3 sync frontend/out s3://${aws_s3_bucket.site.id}/ --delete
      aws cloudfront create-invalidation --distribution-id ${aws_cloudfront_distribution.site.id} --paths "/*"
    Open: https://${aws_cloudfront_distribution.site.domain_name}
    Remove everything: terraform destroy
  EOT
}
