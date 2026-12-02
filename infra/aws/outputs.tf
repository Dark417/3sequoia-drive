output "alb_dns_name" {
  description = "Public ALB DNS name serving ui-web (/) and api-gateway (/graphql)."
  value       = module.ecs.alb_dns_name
}

output "graphql_endpoint" {
  description = "Public GraphQL endpoint routed through ALB -> api-gateway -> graphql-gateway."
  value       = "http://${module.ecs.alb_dns_name}/graphql"
}

output "ecs_cluster_name" {
  description = "ECS Fargate cluster name (migration-ready to EKS in a later phase)."
  value       = module.ecs.cluster_name
}

output "aurora_writer_endpoint" {
  description = "Aurora PostgreSQL Serverless v2 writer endpoint."
  value       = module.aurora.writer_endpoint
}

output "redis_primary_endpoint" {
  description = "ElastiCache Redis primary endpoint backing cache and sliding-window counters."
  value       = module.redis.primary_endpoint
}
