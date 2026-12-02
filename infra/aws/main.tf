locals {
  name_prefix = "${var.project_name}-${var.environment}"
  http_base   = var.active_backend_stack == "java" ? 8080 : 9080
  grpc_base   = var.active_backend_stack == "java" ? 50050 : 50060
}

module "network" {
  source = "./modules/network"

  name_prefix        = local.name_prefix
  vpc_cidr           = var.vpc_cidr
  availability_zones = var.availability_zones
}

module "aurora" {
  source = "./modules/aurora"

  name_prefix            = local.name_prefix
  private_subnet_ids     = module.network.private_subnet_ids
  data_security_group_id = module.network.data_security_group_id
  db_master_username     = var.db_master_username
}

module "redis" {
  source = "./modules/redis"

  name_prefix            = local.name_prefix
  private_subnet_ids     = module.network.private_subnet_ids
  data_security_group_id = module.network.data_security_group_id
}

module "ecs" {
  source = "./modules/ecs"

  name_prefix              = local.name_prefix
  aws_region               = var.aws_region
  vpc_id                   = module.network.vpc_id
  public_subnet_ids        = module.network.public_subnet_ids
  private_subnet_ids       = module.network.private_subnet_ids
  alb_security_group_id    = module.network.alb_security_group_id
  app_security_group_id    = module.network.app_security_group_id
  active_backend_stack     = var.active_backend_stack
  ecr_registry_prefix      = var.ecr_registry_prefix
  container_image_tag      = var.container_image_tag
  http_base_port           = local.http_base
  grpc_base_port           = local.grpc_base
  aurora_writer_endpoint   = module.aurora.writer_endpoint
  aurora_master_secret_arn = module.aurora.master_user_secret_arn
  redis_primary_endpoint   = module.redis.primary_endpoint
  policy_source_endpoint   = var.policy_source_endpoint
}
