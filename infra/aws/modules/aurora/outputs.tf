output "writer_endpoint" {
  value = aws_rds_cluster.this.endpoint
}

output "master_user_secret_arn" {
  value = try(aws_rds_cluster.this.master_user_secret[0].secret_arn, "")
}
