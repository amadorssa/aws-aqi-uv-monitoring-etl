# ☁️ AWS Serverless Environmental Monitor

![Terraform](https://img.shields.io/badge/Infrastructure-Terraform-7B42BC?style=for-the-badge&logo=terraform&logoColor=white)
![AWS](https://img.shields.io/badge/Cloud-AWS-232F3E?style=for-the-badge&logo=amazon-aws&logoColor=white)
![Python](https://img.shields.io/badge/Runtime-Python_3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Frontend-Streamlit-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white)

Proyecto de ingeniería de datos **serverless** y **event-driven** sobre AWS para monitorear, procesar y generar alertas de calidad del aire (European AQI) y radiación UV utilizando la API de **Open-Meteo**.

El objetivo es contar con un pipeline reproducible que pueda desplegarse de forma automática y servir como base para análisis posteriores.

## Contexto del entorno (AWS Academy Learner Lab)

Este proyecto se desarrolló y probó dentro de **AWS Academy Learner Lab**, un entorno de laboratorio educativo proporcionado por AWS.  
Esto implica que:
- La cuenta de AWS es temporal y está pensada para fines de aprendizaje.
- Existen límites de presupuesto y de servicios habilitados, por lo que la arquitectura se centra en un conjunto reducido de servicios.
- La visualización se hostea en una instancia EC2 configurada automáticamente por Terraform para persistencia durante la sesión del laboratorio.
- Todos los datos utilizados son públicos (Open-Meteo) y no se manejan datos sensibles de usuarios ni información corporativa.
- Algunas decisiones de diseño (por ejemplo, región única, despliegue manual de artefactos, ausencia de CI/CD) se tomaron para ajustarse a las restricciones del entorno de laboratorio.

## 📐 Arquitectura

El sistema implementa una arquitectura de **data lake** desacoplada, con dos estrategias de ingesta diferenciadas ("hot path" y "cold path") para optimizar costo y rendimiento.

![Architecture Diagram](docs/architecture-diagram.png)

### Flujo de datos

1. **Ingesta (Extract):**
   - El pipeline cuenta con dos funciones AWS Lambda lanzadas mediante **EventBridge**:
     - **Lambda Extract (current)**: solicita únicamente los datos meteorológicos actuales cada 2 horas.
     - **Lambda Extract (forecast)**: solicita el pronóstico horario de 24 horas una vez al día a las 00:00 GMT-7.
   - Cada ejecución registra su resultado en **DynamoDB IngestState**, incluyendo éxito/error, timestamp, última clave en S3; esto para evitar escrituras redundantes.
   - Ambas lambdas almacenan la respuesta JSON sin procesar en **Amazon S3 (zona Raw)**.  
   - Los datos se guardan con particionamiento estilo Hive para facilitar el uso posterior desde Athena: (`source_id/type/year/month/day`).
  
2. **Transformación (Transform)**  
   - Una función lambda (**Lambda Transformer**) se dispara automáticamente ante eventos `ObjectCreated` en el bucket Raw.  
   - Determina si el archivo pertenece a `current` o `forecast`, normaliza la estructura, aplana el JSON y genera archivos **CSV** listos para consulta analítica.
  
3. **Carga (Load)**  
   - Los datos procesados se almacenan en la zona **S3 Curated**, manteniendo particionado por fuente y fecha.  

4. **Alertas (Event-Driven)**  
   - Una función lambda (**Lambda Alert**) se activa con nuevos objetos en la zona Curated.  
   - Evalúa si se superan los umbrales configurables:
     - `european_aqi > 100` 
     - `uv_index > 8`) 
   - Cuando se supera un umbral, publica una notificación en **Amazon SNS** y la envía por correo electrónico a los suscriptores.  
   - Implementa lógica de anti-spam usando DynamoDB para evitar fatiga de alertas.
  
5. **Catálogo y Análisis**  
   - Los datos son catalogados automáticamente por **AWS Glue** y quedan disponibles para consultas SQL Serverless mediante **Amazon Athena**.
  
6. **Visualización (Dashboard)**
   - Se crea una instancia **EC2 (t3.micro)** que hospeda un dashboard interactivo desarrollado con **Streamlit**.
   - El dashboard se conecta a Athena para consultar los datos procesados y mostrar KPIs, gráficos y tablas en "tiempo real".
   - El código del dashboard se despliega manualmente en la instancia EC2 tras el aprovisionamiento inicial.

## 📂 Estructura del Repositorio

```text
.
├── README.md
├── dashboard                 # Código del dashboard Streamlit
│   ├── .streamlit/           # Configuración del servidor (config.toml)
│   ├── app.py                
│   └── requirements.txt      
├── docs
│   └── architecture-diagram.png
├── infra                     
│   ├── alerting.tf           
│   ├── analyze.tf            
│   ├── catalog.tf 
│   ├── dashboard.tf                     
│   ├── ingest.tf             
│   ├── providers.tf          
│   └── transform.tf          
└── lambdas                   
    ├── alert                 # Lógica de detección de umbrales
    ├── ingest                # Conexión a API Open Meteo
    └── transformer           # Lógica ETL (JSON -> CSV)
```

## 🚀 Despliegue

1. **Pre-requisitos:**
   - AWS CLI configurado con credenciales y región.
   - Terraform instalado.
   - Python 3.12 
  
2. **Preparar artefactos**
   
   Comprimir el código de las funciones Lambda en archivos ZIP para su despliegue:

    ```bash
    cd ../lambdas/ingest
    zip -r ../../infra/ingest_lambda.zip .
    
    cd ../transformer
    zip -r ../../infra/transform_lambda.zip .
    
    cd ../alert
    zip -r ../../infra/alert_lambda.zip .
    ```
    
    Estos artefactos (*_lambda.zip) son referenciados por los módulos de Terraform para crear las funciones Lambda.

3. **Inicializar y desplegar infraestructura con Terraform:**
    ```bash
    cd ../infra
    terraform init
    terraform apply
    ```

   *Al finalizar, Terraform mostrará la IP pública del dashboard en la terminal.*

## 📈 Acceso al Dashboard

La infraestructura incluye una instancia **EC2 (t3.micro)** que se configura automáticamente (User Data) instalando Python y las librerías necesarias.

1. Como Terraform crea la infraestructura pero no sincroniza código local continuamente, para actualizar app.py:
   - Conéctate vía EC2 Instance Connect (desde la consola AWS).
   - Copia el contenido de `dashboard/app.py` al servidor.
   - Ejecuta:
      ```bash
      nohup python3 -m streamlit run app.py > dashboard.log 2>&1 &
      ```

2. Al terminar el `terraform apply`, busca el output `dashboard_public_ip`. Accede en tu navegador a: `http://<IP_PUBLICA>:8501`

**El dashboard permite visualizar:**
- Indicadores KPI en "tiempo real" (UV y AQI).
- Gráficos de pronóstico diarios a 24 horas.
- Tablas de datos crudos.


## 🧹 Limpieza

Para destruir todos los recursos y evitar costos innecesarios en el laboratorio cuando no se esté utilizando el sistema:
```bash
cd /infra
terraform destroy
```