import streamlit as st
import pandas as pd
import altair as alt
import awswrangler as wr
import boto3 
from datetime import datetime

# ==========================
# 1. CONFIGURACIÓN
# ==========================
boto3.setup_default_session(region_name="us-east-1")
st.set_page_config(
    page_title="Monitor Ambiental Hermosillo",
    layout="wide",
    page_icon="☁️",
)

DATABASE_NAME = "env_monitor_db"
TABLE_NAME = "env_metrics_curated"
ATHENA_OUTPUT_LOCATION = "s3://env-monitoring-raw-topicos/athena-results/"

# ==========================
# 2. FUNCIONES DE DATOS
# ==========================
@st.cache_data(ttl=3600) # Cache de 10 minutos
def load_data():
    """
    Consulta los datos usando AWS SDK (Wrangler) a través de Athena.
    """
    try:
        # SQL simple y efectivo. Athena hace el trabajo duro.
        query = f"""
        SELECT 
            timestamp, 
            record_type, 
            european_aqi, 
            uv_index 
        FROM "{DATABASE_NAME}"."{TABLE_NAME}"
        ORDER BY timestamp ASC
        """
        
        df = wr.athena.read_sql_query(
            sql=query,
            database=DATABASE_NAME,
            s3_output=ATHENA_OUTPUT_LOCATION,
            ctas_approach=False
        )
        return df
    except Exception as e:
        st.error(f"Error conectando a Athena: {e}")
        return pd.DataFrame()

def process_data(df):
    """Separa los datos en Actual y Pronóstico"""
    if df.empty:
        return None, pd.DataFrame()

    # Convertir a objetos datetime
    df['timestamp'] = pd.to_datetime(df['timestamp'])

    # --- Lógica Current ---
    # Filtramos por tipo y tomamos el último registro disponible
    df_current = df[df['record_type'] == 'current']
    
    if not df_current.empty:
        current_data = df_current.iloc[-1] # El último dato real
    else:
        current_data = None

    # --- Lógica Forecast ---
    # Tomamos solo datos futuros (o del día)
    df_forecast = df[df['record_type'] == 'forecast']
    
    return current_data, df_forecast

def get_category_color(val, tipo):
    """
    Ayuda visual para colorear métricas.
    Streamlit solo soporta 3 colores semánticos en metric():
    - "normal"  (Verde/Bueno)
    - "off"     (Gris/Neutro/Moderado)
    - "inverse" (Rojo/Malo/Alerta)
    """
    if val is None: return "off"
    
    if tipo == 'uv':
        # uv <= 2 low (Bajo) -> Verde
        if val <= 2: 
            return "normal" 
        
        # uv > 2 y <= 5 moderate (Moderado) -> Gris/Neutro
        elif val <= 5: 
            return "off"    
        
        # Cualquier valor > 5 (High, Very High, Extreme) -> Rojo
        # uv > 5 y <= 7 high
        # uv > 7 y <= 10 very high
        # uv > 10 extreme
        else: 
            return "inverse" 
        
    if tipo == 'aqi':
        # aqi <= 20 good (Bueno) -> Verde
        if val <= 20: 
            return "normal"
            
        # aqi > 20 y <= 40 fair (Razonable) -> Verde
        elif val <= 40: 
            return "normal"
            
        # aqi > 40 y <= 60 moderate (Moderado) -> Gris/Neutro
        elif val <= 60: 
            return "off"
            
        # Cualquier valor > 60 (Poor, Very Poor, Extremely Poor) -> Rojo
        # aqi > 60 y <= 80 poor
        # aqi > 80 y <= 100 very poor
        # aqi > 100 extremly poor
        else: 
            return "inverse"

    return "off"

def get_category_label(val, tipo):
    """Retorna el nombre de la categoría según tus escalas"""
    if val is None: return "-"
    
    if tipo == 'uv':
        if val <= 2: return "Bajo"
        elif val <= 5: return "Moderado"
        elif val <= 7: return "Alto"
        elif val <= 10: return "Muy Alto"
        else: return "Extremo"
        
    if tipo == 'aqi':
        if val <= 20: return "Bueno"
        elif val <= 40: return "Aceptable"
        elif val <= 60: return "Moderado"
        elif val <= 80: return "Malo"
        elif val <= 100: return "Muy Malo"
        else: return "Peligroso"
    
    return ""

# ==========================
# 3. INTERFAZ DE USUARIO
# ==========================
st.title("☁️ Monitor de calidad del aire (EAQI) y UV")
st.caption("Hermosillo, Sonora, México")
st.divider()

# Cargar datos
with st.spinner('Consultando Athena...'):
    raw_df = load_data()
    current, forecast = process_data(raw_df)

if not raw_df.empty:
    # --- SECCIÓN TIEMPO ACTUAL ---
    st.subheader("Condiciones actuales")
    
    col1, col2, col3 = st.columns(3)
    
    if current is not None:
        uv_val = float(current['uv_index'])
        aqi_val = float(current['european_aqi'])
        time_val = current['timestamp'].strftime('%H:%M %p')
        
        # 1. Obtenemos Color y Etiqueta dinámica
        uv_label = get_category_label(uv_val, 'uv')     # Ej: "Muy Alto"
        uv_color = get_category_color(uv_val, 'uv')     # Ej: "inverse"
        
        aqi_label = get_category_label(aqi_val, 'aqi')  # Ej: "Buena"
        aqi_color = get_category_color(aqi_val, 'aqi')  # Ej: "normal"
        
        # 2. Mostramos la métrica usando la etiqueta dinámica en 'delta'
        col1.metric(
            label="Índice UV", 
            value=f"{uv_val:.1f}", 
            delta=uv_label,        # <-- Aquí se mostrará el texto "Muy Alto"
            delta_color=uv_color
        )
        
        col2.metric(
            label="Calidad Aire (AQI)", 
            value=f"{aqi_val:.0f}", 
            delta=aqi_label,       # <-- Aquí se mostrará el texto "Buena"
            delta_color=aqi_color
        )
        col3.info(f"Última actualización: {time_val}")
    else:
        st.warning("Esperando datos de tiempo real (Current)...")

    st.divider()

    # --- SECCIÓN PRONÓSTICO ---    
    if not forecast.empty:
        # UV: Mínimo 11, o el máximo dato real si es mayor a 11 (más un margen de 1)
        max_uv_data = forecast['uv_index'].max()
        y_domain_uv = [0, max(11, max_uv_data + 1)] 

        # AQI: Mínimo 100, o el máximo dato real si es mayor
        max_aqi_data = forecast['european_aqi'].max()
        y_domain_aqi = [0, max(100, max_aqi_data + 10)]
        
        # Obtener fecha dinámica del pronóstico
        # Tomamos el timestamp mínimo y lo formateamos (Ej: 26/11/2025)
        fecha_pronostico = forecast['timestamp'].min().strftime('%d/%m/%Y')
        st.subheader(f"Pronóstico para el {fecha_pronostico}")

        # 1. Gráfico UV
        chart_uv = alt.Chart(forecast).mark_area(
            line={'color':'orange'},
            color=alt.Gradient(
                gradient='linear',
                stops=[alt.GradientStop(color='white', offset=0),
                       alt.GradientStop(color='orange', offset=1)],
                x1=1, x2=1, y1=1, y2=0
            )
        ).encode(
            x=alt.X('timestamp:T', title='Hora', axis=alt.Axis(format='%H:%M')),
            y=alt.Y('uv_index:Q', title='Índice UV', scale=alt.Scale(domain=y_domain_uv)),
            tooltip=['timestamp', 'uv_index']
        ).properties(height=200, title="Radiación UV esparada")
        
        # 2. Gráfico AQI
        chart_aqi = alt.Chart(forecast).mark_line(color='teal').encode(
            x=alt.X('timestamp:T', title='Hora', axis=alt.Axis(format='%H:%M')),
            y=alt.Y('european_aqi:Q', title='AQI', scale=alt.Scale(domain=y_domain_aqi)),
            tooltip=['timestamp', 'european_aqi']
        ).properties(height=200, title="Calidad del aire esperada")

        c_left, c_right = st.columns(2)
        c_left.altair_chart(chart_uv, use_container_width=True)
        c_right.altair_chart(chart_aqi, use_container_width=True)
        
        with st.expander("Ver datos crudos"):
            st.dataframe(raw_df)
    else:
        st.info("No hay datos de pronóstico disponibles aún.")

else:
    st.error("No se encontraron datos en la tabla. Verifica que el Glue Crawler haya corrido exitosamente.")