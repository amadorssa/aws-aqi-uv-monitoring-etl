# ==========================================
# 1. BUSCAR LA IMAGEN (AMI) MÁS RECIENTE
# ==========================================
# Esto busca automáticamente la última versión de Amazon Linux 2023
data "aws_ami" "amazon_linux_2023" {
  most_recent = true
  owners      = ["amazon"]

  filter {
    name   = "name"
    values = ["al2023-ami-2023.*-x86_64"]
  }
}

# ==========================================
# 2. SEGURIDAD (FIREWALL)
# ==========================================
resource "aws_security_group" "dashboard_sg" {
  name        = "dashboard-security-group"
  description = "Permitir SSH y Streamlit"

  # Regla de entrada: SSH (Puerto 22)
  ingress {
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  # Regla de entrada: Streamlit (Puerto 8501)
  ingress {
    from_port   = 8501
    to_port     = 8501
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  # Regla de salida: Permitir todo (para instalar librerias)
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

# ==========================================
# 3. PERMISOS (IAM PROFILE)
# ==========================================
# Creamos un perfil de instancia para conectar el LabRole a la EC2
resource "aws_iam_instance_profile" "dashboard_profile" {
  name = "DashboardInstanceProfile"
  role = data.aws_iam_role.lab_role.name
}

# ==========================================
# 4. LA INSTANCIA EC2
# ==========================================
resource "aws_instance" "dashboard_server" {
  ami           = data.aws_ami.amazon_linux_2023.id
  instance_type = "t3.micro" # t3.micro es mas moderna que t2, incluida en free tier

  # Conectamos seguridad y permisos
  vpc_security_group_ids = [aws_security_group.dashboard_sg.id]
  iam_instance_profile   = aws_iam_instance_profile.dashboard_profile.name

  # Script de inicio automático (User Data)
  # Instala todo lo necesario al arrancar por primera vez
  user_data = <<-EOF
              #!/bin/bash
              dnf update -y
              dnf install python3-pip git -y
              pip3 install streamlit awswrangler pandas altair boto3 plotly
              mkdir /home/ec2-user/dashboard
              chown ec2-user:ec2-user /home/ec2-user/dashboard
              EOF

  tags = {
    Name = "Dashboard-Server"
  }
}

# ==========================================
# 5. OUTPUTS (PARA VER LA IP)
# ==========================================
output "dashboard_public_ip" {
  description = "IP Publica para conectar al Dashboard"
  value       = aws_instance.dashboard_server.public_ip
}

output "dashboard_ssh_command" {
  description = "Comando para conectar por SSH (si tienes la llave)"
  value       = "ssh ec2-user@${aws_instance.dashboard_server.public_ip}"
}