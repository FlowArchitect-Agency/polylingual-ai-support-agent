variable "aws_region" {
  type = string
}

variable "project_name" {
  type    = string
  default = "polylingual-support"
}

variable "vpc_cidr" {
  type    = string
  default = "10.24.0.0/16"
}

variable "db_username" {
  type    = string
  default = "polylingual"
}

variable "db_password" {
  type        = string
  sensitive   = true
  default     = ""
  description = "Optional database password. Terraform generates a unique secret when omitted."
}

variable "backend_image" {
  type        = string
  description = "Immutable backend container image URI, for example ECR_URI:sha"
}

variable "anthropic_api_key" {
  type      = string
  sensitive = true
  default   = ""
}

variable "anthropic_model" {
  type    = string
  default = "claude-sonnet-4-20250514"
}

variable "llm_provider" {
  type        = string
  default     = "nvidia"
  description = "Hosted model adapter to use at runtime."

  validation {
    condition     = contains(["anthropic", "nvidia"], var.llm_provider)
    error_message = "llm_provider must be either anthropic or nvidia."
  }
}

variable "nvidia_api_key" {
  type      = string
  sensitive = true
  default   = ""
}

variable "nvidia_base_url" {
  type    = string
  default = "https://integrate.api.nvidia.com/v1"
}

variable "nvidia_model" {
  type    = string
  default = "z-ai/glm-5.2"
}

variable "nvidia_enable_thinking" {
  type        = bool
  default     = false
  description = "Keep routine support answers fast; enable only for complex agentic requests."
}

variable "nvidia_max_tokens" {
  type    = number
  default = 280
}

variable "nvidia_request_timeout_seconds" {
  type    = number
  default = 35
}
