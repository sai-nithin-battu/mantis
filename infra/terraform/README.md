# Terraform

The active configuration is an Azure sketch. `enable_resources` defaults to false.

The previous file described unapplied AWS resources for S3 and ECS. That sketch is no longer the active configuration. It remains in git history. It was never applied.

Terraform is not installed in the environment that wrote these files. `terraform fmt` and `terraform validate` were not run. Provider plugins were not downloaded. `terraform apply` was not run. No Azure subscription was authenticated.

State files can store resource identifiers and the sensitive PostgreSQL password variable. Do not commit `terraform.tfstate`. Use a locked remote backend before any real plan. This directory does not configure a backend, so a local plan would write state on the operator's disk.

Secret values are inputs. They are not hardcoded and they are not outputs.
