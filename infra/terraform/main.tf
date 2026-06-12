terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.region
}

data "aws_ami" "ubuntu" {
  most_recent = true
  owners      = ["099720109477"] # Canonical

  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }
}

resource "aws_key_pair" "serverchi" {
  key_name   = "serverchi"
  public_key = var.ssh_public_key
}

resource "aws_security_group" "serverchi" {
  name        = "serverchi"
  description = "serverchi PaaS host"

  ingress {
    description = "SSH"
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = [var.admin_cidr]
  }

  ingress {
    description = "HTTP (redirects to HTTPS)"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  ingress {
    description = "HTTPS"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_instance" "serverchi" {
  ami                    = data.aws_ami.ubuntu.id
  instance_type          = var.instance_type
  key_name               = aws_key_pair.serverchi.key_name
  vpc_security_group_ids = [aws_security_group.serverchi.id]
  user_data              = file("${path.module}/user-data.sh")

  root_block_device {
    volume_size = 40 # image builds eat disk fast
    volume_type = "gp3"
  }

  tags = {
    Name = "serverchi"
  }
}

resource "aws_eip" "serverchi" {
  instance = aws_instance.serverchi.id
}

output "public_ip" {
  value       = aws_eip.serverchi.public_ip
  description = "Point serverchi.uz A record and *.serverchi.uz at this IP"
}
