variable "aws_region" {
  description = "Region for the bucket, cluster, and log group."
  type        = string
  default     = "eu-west-2"
}

variable "name_prefix" {
  description = "Prefix for the cluster, service, roles, and task family."
  type        = string
  default     = "mantis"
}

variable "bucket_name" {
  description = "Globally unique name for the encrypted audit-document bucket."
  type        = string
}

variable "container_image" {
  description = "ECR image URI built from the repository Dockerfile, including the tag."
  type        = string
}

variable "ecr_repository_name" {
  description = "ECR repository the execution role may pull. Must match container_image."
  type        = string
  default     = "mantis"
}

variable "vpc_id" {
  description = "VPC that hosts the Fargate tasks."
  type        = string
}

variable "subnet_ids" {
  description = "Subnets for the Fargate service. Use private subnets with a NAT route when assign_public_ip is false."
  type        = list(string)
}

variable "ingress_cidr_blocks" {
  description = "CIDR blocks allowed to reach port 8000. Prefer the load-balancer subnets rather than the open internet."
  type        = list(string)
}

variable "assign_public_ip" {
  description = "Give tasks a public address. Leave false when the subnets use NAT."
  type        = bool
  default     = false
}

variable "desired_count" {
  description = "Number of Fargate tasks."
  type        = number
  default     = 1
}

variable "task_cpu" {
  description = "Fargate CPU units. 1024 is one vCPU, which leaves room for local embeddings."
  type        = string
  default     = "1024"
}

variable "task_memory" {
  description = "Fargate memory in MiB. 2048 pairs with 1024 CPU units."
  type        = string
  default     = "2048"
}

variable "pinecone_index_name" {
  description = "Pinecone index the task reads. The API key is supplied separately."
  type        = string
  default     = "mantis-policies"
}

variable "groq_api_key_secret_arn" {
  description = "Secrets Manager or SSM ARN for GROQ_API_KEY. Leave empty to run the rules-based review."
  type        = string
  default     = ""
  sensitive   = true
}

variable "pinecone_api_key_secret_arn" {
  description = "Secrets Manager or SSM ARN for PINECONE_API_KEY. Leave empty to use the in-memory index."
  type        = string
  default     = ""
  sensitive   = true
}
