output "bucket_name" {
  description = "Audit document bucket."
  value       = aws_s3_bucket.audit.bucket
}

output "bucket_arn" {
  description = "ARN of the audit document bucket."
  value       = aws_s3_bucket.audit.arn
}

output "cluster_name" {
  description = "ECS cluster name."
  value       = aws_ecs_cluster.mantis.name
}

output "service_name" {
  description = "ECS service name."
  value       = aws_ecs_service.mantis.name
}

output "task_definition_arn" {
  description = "ARN of the Fargate task definition."
  value       = aws_ecs_task_definition.mantis.arn
}

output "log_group_name" {
  description = "CloudWatch log group for the task."
  value       = aws_cloudwatch_log_group.mantis.name
}

output "execution_role_arn" {
  description = "Role used to pull the image and write logs."
  value       = aws_iam_role.execution.arn
}

output "task_role_arn" {
  description = "Role assumed by the running container for the audit bucket."
  value       = aws_iam_role.task.arn
}
