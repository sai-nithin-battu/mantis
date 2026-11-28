# Mantis on AWS

This directory is the production layout for Mantis. It does not apply anything by itself.

It creates:

- An S3 bucket for uploaded PDFs and exported JSON reports. Objects are encrypted with AES-256, public access is blocked, insecure transport is denied, and objects expire after 7 days.
- An ECS cluster, a Fargate task definition, and a service. The task runs the image built from the repository `Dockerfile` and listens on port 8000.
- A CloudWatch log group, `/ecs/mantis`, kept for 14 days. The task sets `MANTIS_LOG_FORMAT=json`, so each log line is one JSON object.
- Two roles. The execution role can pull the ECR image and write to the log group. The task role can list, get, and put objects only in the audit bucket.

The Pinecone index used by the application stays in `us-east-1`. The default AWS region here is `eu-west-2`. The task needs outbound HTTPS to Groq, Pinecone, and AWS APIs.

## Before you plan

Build and push the image to ECR, then copy `terraform.tfvars.example` to `terraform.tfvars` and fill in the bucket name, image URI, VPC, subnets, and the CIDR that may reach port 8000. Put API keys in Secrets Manager or SSM and pass only the ARNs. Do not write key values into `terraform.tfvars`.

```bash
cd infra/terraform
terraform init
terraform plan
```

`terraform apply` is the step that creates the resources. Run it from an account you intend to use.
