# AWS Infrastructure (`dev`)

> Terraform configuration for Sequoia Drive's `dev` cloud environment on AWS. Validated offline in Phase 1 — **do not run `terraform apply` until cloud deployment is requested**.

## Modules

| Module | AWS Resources | Purpose |
|---|---|---|
| `modules/network` | VPC, 2 public + 2 private subnets, NAT GW, `alb`/`app`/`data` SGs | Isolates public ALB from private ECS tasks, Aurora, and Redis |
| `modules/aurora` | Aurora PostgreSQL Serverless v2 (`0.5-2 ACU`), Secrets Manager password | Relational datastore for `user`, `fleet`, and `booking` (`APP_ENV=dev`) |
| `modules/redis` | ElastiCache Redis 7 (`cache.t4g.micro`) | Shared cache and atomic sliding-window + burst rate-limit counters |
| `modules/ecs` | ECS Fargate cluster, ALB, Cloud Map (`sequoia.internal`), 6 services | Runs `ui-web`, `api-gateway`, `graphql-gateway`, and the 3 domain subgraphs |

## Offline Validation Commands

```powershell
terraform -chdir=infra/aws init -backend=false
terraform -chdir=infra/aws fmt -check -recursive
terraform -chdir=infra/aws validate
```

## Notes

- **Stack toggle**: set `active_backend_stack = "java"` (`1java`) or `"python"` (`2python`) in `dev.tfvars`.
- **Load balancer switch**: ECS injects `GATEWAY_LB_STRATEGY=aws_alb_passthrough` so AWS ALB + ECS Cloud Map handle task balancing in cloud while keeping the handwritten `NaiveLoadBalancer` switchable in code.
- **EKS path**: `network`, `aurora`, and `redis` modules remain unchanged when adding a future `modules/eks` sibling alongside `modules/ecs`.
