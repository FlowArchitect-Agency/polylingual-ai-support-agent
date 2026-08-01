output "public_url" { value = "https://${aws_cloudfront_distribution.site.domain_name}" }
output "api_url" { value = "https://${aws_cloudfront_distribution.site.domain_name}/api/v1" }
output "ecr_repository_url" { value = aws_ecr_repository.api.repository_url }
output "database_endpoint" { value = aws_db_instance.main.address }
