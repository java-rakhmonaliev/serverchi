variable "region" {
  description = "AWS region (ap-south-1 Mumbai has the best latency to Uzbekistan)"
  type        = string
  default     = "ap-south-1"
}

variable "instance_type" {
  description = "t3.small (2GB + swap) is the floor; t3.medium if builds feel slow"
  type        = string
  default     = "t3.small"
}

variable "ssh_public_key" {
  description = "Public key for SSH access (contents of ~/.ssh/id_ed25519.pub)"
  type        = string
}

variable "admin_cidr" {
  description = "CIDR allowed to SSH (your IP /32; 0.0.0.0/0 to allow anywhere)"
  type        = string
  default     = "0.0.0.0/0"
}
