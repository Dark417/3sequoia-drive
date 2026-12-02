variable "project_name" {
  description = "Short project slug used in AWS resource names."
  type        = string
  default     = "sequoia"
}

variable "environment" {
  description = "Cloud environment name (only dev is provisioned in cloud for now)."
  type        = string
  default     = "dev"

  validation {
    condition     = contains(["dev"], var.environment)
    error_message = "Only the 'dev' cloud environment is enabled in Phase 1."
  }
}

variable "aws_region" {
  description = "Primary AWS region."
  type        = string
  default     = "us-west-2"
}

variable "vpc_cidr" {
  description = "CIDR block for the Sequoia Drive VPC."
  type        = string
  default     = "10.20.0.0/16"
}

variable "availability_zones" {
  description = "Two AZs used by ALB, ECS Fargate, Aurora, and ElastiCache."
  type        = list(string)
  default     = ["us-west-2a", "us-west-2b"]
}

variable "active_backend_stack" {
  description = "Which sibling implementation backs ECS services ('java' for 1java or 'python' for 2python)."
  type        = string
  default     = "python"

  validation {
    condition     = contains(["java", "python"], var.active_backend_stack)
    error_message = "active_backend_stack must be 'java' or 'python'."
  }
}

variable "container_image_tag" {
  description = "Container image tag deployed across Sequoia Drive ECS tasks."
  type        = string
  default     = "dev-latest"
}

variable "ecr_registry_prefix" {
  description = "Container registry prefix (for example <account>.dkr.ecr.us-west-2.amazonaws.com/sequoia-drive)."
  type        = string
  default     = "000000000000.dkr.ecr.us-west-2.amazonaws.com/sequoia-drive"
}

variable "db_master_username" {
  description = "Master username for Aurora PostgreSQL (password managed in Secrets Manager)."
  type        = string
  default     = "sequoia_admin"
}

variable "policy_source_endpoint" {
  description = "Optional etcd or ZooKeeper endpoint for rate-limiter policy watch; empty uses seeded startup policy."
  type        = string
  default     = ""
}
