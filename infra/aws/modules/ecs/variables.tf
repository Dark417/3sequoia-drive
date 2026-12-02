variable "name_prefix" {
  type = string
}

variable "aws_region" {
  type = string
}

variable "vpc_id" {
  type = string
}

variable "public_subnet_ids" {
  type = list(string)
}

variable "private_subnet_ids" {
  type = list(string)
}

variable "alb_security_group_id" {
  type = string
}

variable "app_security_group_id" {
  type = string
}

variable "active_backend_stack" {
  type = string
}

variable "ecr_registry_prefix" {
  type = string
}

variable "container_image_tag" {
  type = string
}

variable "http_base_port" {
  type = number
}

variable "grpc_base_port" {
  type = number
}

variable "aurora_writer_endpoint" {
  type = string
}

variable "aurora_master_secret_arn" {
  type = string
}

variable "redis_primary_endpoint" {
  type = string
}

variable "policy_source_endpoint" {
  type = string
}
