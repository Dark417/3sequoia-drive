locals {
  dns_namespace = "sequoia.internal"

  services = {
    ui-web = {
      image     = "${var.ecr_registry_prefix}/ui-web:${var.container_image_tag}"
      http_port = 5173
      grpc_port = null
      env = {
        VITE_GRAPHQL_URL = "/graphql"
      }
    }
    api-gateway = {
      image     = "${var.ecr_registry_prefix}/${var.active_backend_stack}-api-gateway:${var.container_image_tag}"
      http_port = var.http_base_port
      grpc_port = null
      env = {
        APP_ENV                 = "dev"
        GATEWAY_LB_STRATEGY     = "aws_alb_passthrough"
        GATEWAY_ROUTER_STRATEGY = "aws_passthrough"
        RATELIMIT_ALGORITHM     = "sliding_window_burst"
        RATELIMIT_STORE         = "redis"
        REDIS_HOST              = var.redis_primary_endpoint
        REDIS_PORT              = "6379"
        POLICY_SOURCE_ENDPOINT  = var.policy_source_endpoint
        UPSTREAM_GRAPHQL_URL    = "http://graphql-gateway.${local.dns_namespace}:${var.http_base_port + 1}/graphql"
      }
    }
    graphql-gateway = {
      image     = "${var.ecr_registry_prefix}/${var.active_backend_stack}-graphql-gateway:${var.container_image_tag}"
      http_port = var.http_base_port + 1
      grpc_port = null
      env = {
        APP_ENV            = "dev"
        USER_SUBGRAPH_URL  = "http://user-service.${local.dns_namespace}:${var.http_base_port + 2}/graphql"
        FLEET_SUBGRAPH_URL = "http://fleet-service.${local.dns_namespace}:${var.http_base_port + 3}/graphql"
        BOOK_SUBGRAPH_URL  = "http://booking-service.${local.dns_namespace}:${var.http_base_port + 4}/graphql"
      }
    }
    user-service = {
      image     = "${var.ecr_registry_prefix}/${var.active_backend_stack}-user-service:${var.container_image_tag}"
      http_port = var.http_base_port + 2
      grpc_port = var.grpc_base_port + 2
      env = {
        APP_ENV       = "dev"
        DB_HOST       = var.aurora_writer_endpoint
        DB_NAME       = "sequoiadrive"
        DB_SCHEMA     = "user_svc"
        DB_SECRET_ARN = var.aurora_master_secret_arn
        REDIS_HOST    = var.redis_primary_endpoint
      }
    }
    fleet-service = {
      image     = "${var.ecr_registry_prefix}/${var.active_backend_stack}-fleet-service:${var.container_image_tag}"
      http_port = var.http_base_port + 3
      grpc_port = var.grpc_base_port + 3
      env = {
        APP_ENV       = "dev"
        DB_HOST       = var.aurora_writer_endpoint
        DB_NAME       = "sequoiadrive"
        DB_SCHEMA     = "fleet_svc"
        DB_SECRET_ARN = var.aurora_master_secret_arn
        REDIS_HOST    = var.redis_primary_endpoint
      }
    }
    booking-service = {
      image     = "${var.ecr_registry_prefix}/${var.active_backend_stack}-booking-service:${var.container_image_tag}"
      http_port = var.http_base_port + 4
      grpc_port = var.grpc_base_port + 4
      env = {
        APP_ENV           = "dev"
        DB_HOST           = var.aurora_writer_endpoint
        DB_NAME           = "sequoiadrive"
        DB_SCHEMA         = "booking_svc"
        DB_SECRET_ARN     = var.aurora_master_secret_arn
        REDIS_HOST        = var.redis_primary_endpoint
        FLEET_GRPC_TARGET = "fleet-service.${local.dns_namespace}:${var.grpc_base_port + 3}"
        USER_GRPC_TARGET  = "user-service.${local.dns_namespace}:${var.grpc_base_port + 2}"
      }
    }
  }
}

resource "aws_ecs_cluster" "this" {
  name = "${var.name_prefix}-cluster"

  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}

resource "aws_service_discovery_private_dns_namespace" "this" {
  name = local.dns_namespace
  vpc  = var.vpc_id
}

resource "aws_cloudwatch_log_group" "services" {
  name              = "/ecs/${var.name_prefix}"
  retention_in_days = 7
}

data "aws_iam_policy_document" "ecs_task_assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "execution" {
  name               = "${var.name_prefix}-ecs-exec-role"
  assume_role_policy = data.aws_iam_policy_document.ecs_task_assume.json
}

resource "aws_iam_role_policy_attachment" "execution_default" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role" "task" {
  name               = "${var.name_prefix}-ecs-task-role"
  assume_role_policy = data.aws_iam_policy_document.ecs_task_assume.json
}

resource "aws_lb" "public" {
  name               = "${var.name_prefix}-alb"
  internal           = false
  load_balancer_type = "application"
  security_groups    = [var.alb_security_group_id]
  subnets            = var.public_subnet_ids
}

resource "aws_lb_target_group" "ui_web" {
  name        = "${var.name_prefix}-ui"
  port        = local.services["ui-web"].http_port
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = var.vpc_id

  health_check {
    path = "/"
  }
}

resource "aws_lb_target_group" "api_gateway" {
  name        = "${var.name_prefix}-gw"
  port        = local.services["api-gateway"].http_port
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = var.vpc_id

  health_check {
    path = "/healthz"
  }
}

resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.public.arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.ui_web.arn
  }
}

resource "aws_lb_listener_rule" "graphql_to_gateway" {
  listener_arn = aws_lb_listener.http.arn
  priority     = 10

  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.api_gateway.arn
  }

  condition {
    path_pattern {
      values = ["/graphql*", "/healthz"]
    }
  }
}

resource "aws_service_discovery_service" "this" {
  for_each = local.services

  name = each.key

  dns_config {
    namespace_id = aws_service_discovery_private_dns_namespace.this.id

    dns_records {
      ttl  = 10
      type = "A"
    }
  }
}

resource "aws_ecs_task_definition" "this" {
  for_each = local.services

  family                   = "${var.name_prefix}-${each.key}"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = "256"
  memory                   = "512"
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn

  container_definitions = jsonencode([
    {
      name      = each.key
      image     = each.value.image
      essential = true
      portMappings = concat(
        [
          {
            containerPort = each.value.http_port
            protocol      = "tcp"
          }
        ],
        each.value.grpc_port != null ? [
          {
            containerPort = each.value.grpc_port
            protocol      = "tcp"
          }
        ] : []
      )
      environment = [
        for k, v in each.value.env : {
          name  = k
          value = tostring(v)
        }
      ]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-group         = aws_cloudwatch_log_group.services.name
          awslogs-region        = var.aws_region
          awslogs-stream-prefix = each.key
        }
      }
    }
  ])
}

resource "aws_ecs_service" "this" {
  for_each = local.services

  name            = "${var.name_prefix}-${each.key}"
  cluster         = aws_ecs_cluster.this.id
  task_definition = aws_ecs_task_definition.this[each.key].arn
  desired_count   = 1
  launch_type     = "FARGATE"

  network_configuration {
    subnets          = var.private_subnet_ids
    security_groups  = [var.app_security_group_id]
    assign_public_ip = false
  }

  service_registries {
    registry_arn = aws_service_discovery_service.this[each.key].arn
  }

  dynamic "load_balancer" {
    for_each = each.key == "ui-web" ? [aws_lb_target_group.ui_web.arn] : (
      each.key == "api-gateway" ? [aws_lb_target_group.api_gateway.arn] : []
    )

    content {
      target_group_arn = load_balancer.value
      container_name   = each.key
      container_port   = each.value.http_port
    }
  }

  depends_on = [aws_lb_listener.http]
}
