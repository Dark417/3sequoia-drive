# GCP Infrastructure Placeholder (Backup Cloud)

> Reserved directory for Sequoia Drive's backup multi-cloud Terraform layout on Google Cloud Platform.

## Planned Service Mapping (AWS → GCP)

| Sequoia Drive Layer | Primary (AWS `infra/aws/`) | Backup Plan (GCP `infra/gcp/`) |
|---|---|---|
| Container Compute | ECS Fargate (EKS later) | Cloud Run Services (GKE Autopilot later) |
| Edge Load Balancer | Application Load Balancer (ALB) | Global External Application Load Balancer |
| Relational DB | Aurora PostgreSQL Serverless v2 | Cloud SQL for PostgreSQL (or AlloyDB) |
| Cache / RL Counters | ElastiCache for Redis | Memorystore for Redis |
| Secret Management | AWS Secrets Manager | Secret Manager |
| Image Registry | ECR | Artifact Registry |
| Workload Identity | ECS task role per service | Service account per Cloud Run service |
| Private Networking | VPC subnets + security groups | Direct VPC egress (or Serverless VPC Access connector) |

## Status

- Placeholder until P8-b (`docs/Roadmap.md`); application code stays cloud-agnostic (`APP_ENV`, standard PostgreSQL JDBC/asyncpg URL, standard Redis URL) so GCP modules can drop in here without touching service code.
