import asyncio
import asyncpg
import sys
from datetime import datetime
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
import json
import os


# Configurar logging a archivo en lugar de stdout
LOG_FILE = "mcp_server.log"

def log(message):
    """Escribe logs a archivo en lugar de stdout para no interferir con MCP"""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{timestamp}] {message}\n")
    # También escribir a stderr (no interfiere con MCP)
    print(message, file=sys.stderr)

# Configuración de la base de datos
DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "database": "test_db",
    "user": "postgres",
    "password": "root"
}

# Configuración de Email (SMTP)
EMAIL_CONFIG = {
    "smtp_server": "smtp.gmail.com",  # Cambiar según tu proveedor
    "smtp_port": 587,                  # 587 para TLS, 465 para SSL
    "smtp_user": "colquechuraa@gmail.com", # Tu correo
    "smtp_password": os.getenv("smtp_password", "") ,  # Tu contraseña o app password
    "use_tls": True
}

# Crear instancia del servidor MCP
app = Server("postgres-mcp-server")

# Pool de conexiones
db_pool = None

async def init_db():
    """Inicializa el pool de conexiones a PostgreSQL"""
    global db_pool
    log("🔄 Iniciando conexión a PostgreSQL...")
    log(f"   Host: {DB_CONFIG['host']}")
    log(f"   Puerto: {DB_CONFIG['port']}")
    log(f"   Base de datos: {DB_CONFIG['database']}")
    log(f"   Usuario: {DB_CONFIG['user']}")
    
    try:
        db_pool = await asyncpg.create_pool(**DB_CONFIG)
        log("✅ Conexión a PostgreSQL exitosa!")
    except Exception as e:
        log(f"❌ Error al conectar a PostgreSQL: {e}")
        raise

async def close_db():
    """Cierra el pool de conexiones"""
    global db_pool
    if db_pool:
        log("🔄 Cerrando conexión a PostgreSQL...")
        await db_pool.close()
        log("✅ Conexión cerrada")

def format_results_as_html(rows, query=None):
    """
    Formatea resultados de PostgreSQL como tabla HTML
    """
    if not rows:
        return "<p>No se encontraron resultados.</p>"
    
    html = """
    <html>
    <head>
        <style>
            body { font-family: Arial, sans-serif; padding: 20px; }
            h2 { color: #333; }
            table { border-collapse: collapse; width: 100%; margin-top: 20px; }
            th { background-color: #4CAF50; color: white; padding: 12px; text-align: left; }
            td { border: 1px solid #ddd; padding: 8px; }
            tr:nth-child(even) { background-color: #f2f2f2; }
            .query { background-color: #f4f4f4; padding: 10px; border-left: 4px solid #4CAF50; margin: 20px 0; }
            .info { color: #666; font-size: 14px; margin-top: 10px; }
        </style>
    </head>
    <body>
        <h2>Resultados de Consulta PostgreSQL</h2>
    """
    
    if query:
        html += f'<div class="query"><strong>Consulta ejecutada:</strong><br><code>{query}</code></div>'
    
    # Obtener columnas
    columns = list(rows[0].keys())
    
    html += "<table><thead><tr>"
    for col in columns:
        html += f"<th>{col}</th>"
    html += "</tr></thead><tbody>"
    
    # Agregar filas
    for row in rows:
        html += "<tr>"
        for col in columns:
            value = row[col]
            # Formatear valores None y otros tipos
            if value is None:
                value = "<em>NULL</em>"
            elif isinstance(value, datetime):
                value = value.strftime("%Y-%m-%d %H:%M:%S")
            html += f"<td>{value}</td>"
        html += "</tr>"
    
    html += "</tbody></table>"
    html += f'<p class="info">Total de registros: {len(rows)}</p>'
    html += f'<p class="info">Generado el: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}</p>'
    html += "</body></html>"
    
    return html

def format_results_as_text(rows, query=None):
    """
    Formatea resultados de PostgreSQL como texto plano
    """
    if not rows:
        return "No se encontraron resultados."
    
    text = "=" * 80 + "\n"
    text += "RESULTADOS DE CONSULTA POSTGRESQL\n"
    text += "=" * 80 + "\n\n"
    
    if query:
        text += f"Consulta ejecutada:\n{query}\n\n"
        text += "-" * 80 + "\n\n"
    
    # Obtener columnas
    columns = list(rows[0].keys())
    
    # Calcular ancho de columnas
    col_widths = {}
    for col in columns:
        col_widths[col] = len(col)
        for row in rows:
            val_len = len(str(row[col])) if row[col] is not None else 4  # "NULL"
            col_widths[col] = max(col_widths[col], val_len)
    
    # Encabezados
    header = " | ".join(col.ljust(col_widths[col]) for col in columns)
    text += header + "\n"
    text += "-" * len(header) + "\n"
    
    # Filas
    for row in rows:
        values = []
        for col in columns:
            value = row[col]
            if value is None:
                value = "NULL"
            elif isinstance(value, datetime):
                value = value.strftime("%Y-%m-%d %H:%M:%S")
            values.append(str(value).ljust(col_widths[col]))
        text += " | ".join(values) + "\n"
    
    text += "\n" + "=" * 80 + "\n"
    text += f"Total de registros: {len(rows)}\n"
    text += f"Generado el: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
    
    return text

def send_email(to_email, subject, body, cc=None, bcc=None, html=False):
    """
    Envía un correo electrónico
    
    Args:
        to_email: Destinatario (str o lista)
        subject: Asunto del correo
        body: Cuerpo del correo
        cc: Copia (opcional)
        bcc: Copia oculta (opcional)
        html: Si el body es HTML (bool)
    """
    try:
        # Crear mensaje
        msg = MIMEMultipart('alternative')
        msg['From'] = EMAIL_CONFIG['smtp_user']
        
        # Manejar destinatarios múltiples
        if isinstance(to_email, list):
            msg['To'] = ', '.join(to_email)
        else:
            msg['To'] = to_email
            
        msg['Subject'] = subject
        
        # Agregar CC y BCC si existen
        if cc:
            if isinstance(cc, list):
                msg['Cc'] = ', '.join(cc)
            else:
                msg['Cc'] = cc
                
        if bcc:
            if isinstance(bcc, list):
                msg['Bcc'] = ', '.join(bcc)
            else:
                msg['Bcc'] = bcc
        
        # Adjuntar el cuerpo del mensaje
        if html:
            msg.attach(MIMEText(body, 'html'))
        else:
            msg.attach(MIMEText(body, 'plain'))
        
        # Conectar al servidor SMTP
        if EMAIL_CONFIG['use_tls']:
            server = smtplib.SMTP(EMAIL_CONFIG['smtp_server'], EMAIL_CONFIG['smtp_port'])
            server.starttls()
        else:
            server = smtplib.SMTP_SSL(EMAIL_CONFIG['smtp_server'], EMAIL_CONFIG['smtp_port'])
        
        # Login
        server.login(EMAIL_CONFIG['smtp_user'], EMAIL_CONFIG['smtp_password'])
        
        # Obtener todos los destinatarios
        all_recipients = []
        if isinstance(to_email, list):
            all_recipients.extend(to_email)
        else:
            all_recipients.append(to_email)
            
        if cc:
            if isinstance(cc, list):
                all_recipients.extend(cc)
            else:
                all_recipients.append(cc)
                
        if bcc:
            if isinstance(bcc, list):
                all_recipients.extend(bcc)
            else:
                all_recipients.append(bcc)
        
        # Enviar correo
        server.send_message(msg, to_addrs=all_recipients)
        server.quit()
        
        log(f"✅ Email enviado exitosamente a {to_email}")
        return True, "Email enviado exitosamente"
        
    except Exception as e:
        log(f"❌ Error al enviar email: {e}")
        return False, f"Error al enviar email: {str(e)}"

@app.list_tools()
async def list_tools() -> list[Tool]:
    """Lista las herramientas disponibles"""
    log("📋 Cliente solicitó lista de herramientas")
    
    return [
        Tool(
            name="execute_sql",
            description="Ejecuta cualquier consulta SQL en PostgreSQL (SELECT, INSERT, UPDATE, DELETE, CREATE, DROP, ALTER, etc.)",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Consulta SQL a ejecutar (cualquier tipo de comando SQL)"
                    }
                },
                "required": ["query"]
            }
        ),
        Tool(
            name="list_tables",
            description="Lista todas las tablas en la base de datos",
            inputSchema={
                "type": "object",
                "properties": {}
            }
        ),
        Tool(
            name="describe_table",
            description="Describe la estructura de una tabla (columnas, tipos, constraints)",
            inputSchema={
                "type": "object",
                "properties": {
                    "table_name": {
                        "type": "string",
                        "description": "Nombre de la tabla a describir"
                    }
                },
                "required": ["table_name"]
            }
        ),
        Tool(
            name="list_databases",
            description="Lista todas las bases de datos disponibles en el servidor PostgreSQL",
            inputSchema={
                "type": "object",
                "properties": {}
            }
        ),
        Tool(
            name="send_email",
            description="Envía un correo electrónico a uno o más destinatarios",
            inputSchema={
                "type": "object",
                "properties": {
                    "to": {
                        "type": ["string", "array"],
                        "description": "Correo(s) del destinatario. Puede ser un string o array de strings",
                        "items": {"type": "string"}
                    },
                    "subject": {
                        "type": "string",
                        "description": "Asunto del correo"
                    },
                    "body": {
                        "type": "string",
                        "description": "Cuerpo del mensaje"
                    },
                    "cc": {
                        "type": ["string", "array"],
                        "description": "Correo(s) en copia (opcional)",
                        "items": {"type": "string"}
                    },
                    "bcc": {
                        "type": ["string", "array"],
                        "description": "Correo(s) en copia oculta (opcional)",
                        "items": {"type": "string"}
                    },
                    "html": {
                        "type": "boolean",
                        "description": "Si el cuerpo es HTML (default: false)"
                    }
                },
                "required": ["to", "subject", "body"]
            }
        ),
        Tool(
            name="execute_sql_and_email",
            description="Ejecuta una consulta SQL y envía los resultados por correo electrónico (formato HTML o texto)",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Consulta SQL SELECT a ejecutar"
                    },
                    "to": {
                        "type": ["string", "array"],
                        "description": "Correo(s) del destinatario",
                        "items": {"type": "string"}
                    },
                    "subject": {
                        "type": "string",
                        "description": "Asunto del correo"
                    },
                    "message": {
                        "type": "string",
                        "description": "Mensaje adicional a incluir en el correo (opcional)"
                    },
                    "format": {
                        "type": "string",
                        "enum": ["html", "text"],
                        "description": "Formato de los resultados: 'html' para tabla HTML o 'text' para texto plano (default: html)"
                    },
                    "cc": {
                        "type": ["string", "array"],
                        "description": "Correo(s) en copia (opcional)",
                        "items": {"type": "string"}
                    },
                    "bcc": {
                        "type": ["string", "array"],
                        "description": "Correo(s) en copia oculta (opcional)",
                        "items": {"type": "string"}
                    }
                },
                "required": ["query", "to", "subject"]
            }
        )
    ]

@app.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    """Maneja las llamadas a las herramientas"""
    log(f"\n🔧 Herramienta llamada: {name}")
    log(f"   Argumentos: {arguments}")
    
    if name == "list_tables":
        log("   Ejecutando: list_tables")
        async with db_pool.acquire() as conn:
            rows = await conn.fetch("""
                SELECT table_name, table_schema
                FROM information_schema.tables
                WHERE table_schema NOT IN ('pg_catalog', 'information_schema')
                ORDER BY table_schema, table_name
            """)
            
            if not rows:
                log("   ✅ No se encontraron tablas")
                return [TextContent(
                    type="text",
                    text="No se encontraron tablas en la base de datos"
                )]
            
            result = []
            for row in rows:
                result.append(f"{row['table_schema']}.{row['table_name']}")
            
            log(f"   ✅ Tablas encontradas: {len(result)}")
            return [TextContent(
                type="text",
                text=f"Tablas encontradas ({len(result)}):\n" + "\n".join(f"  • {t}" for t in result)
            )]
    
    elif name == "describe_table":
        table_name = arguments.get("table_name", "")
        log(f"   Ejecutando: describe_table para '{table_name}'")
        
        async with db_pool.acquire() as conn:
            try:
                rows = await conn.fetch("""
                    SELECT column_name, data_type, character_maximum_length,
                           is_nullable, column_default
                    FROM information_schema.columns
                    WHERE table_name = $1
                    ORDER BY ordinal_position
                """, table_name)
                
                if not rows:
                    return [TextContent(
                        type="text",
                        text=f"❌ Tabla '{table_name}' no encontrada"
                    )]
                
                result = [f"Estructura de la tabla '{table_name}':\n"]
                for row in rows:
                    nullable = "NULL" if row['is_nullable'] == 'YES' else "NOT NULL"
                    default = f" DEFAULT {row['column_default']}" if row['column_default'] else ""
                    length = f"({row['character_maximum_length']})" if row['character_maximum_length'] else ""
                    result.append(
                        f"  • {row['column_name']}: {row['data_type']}{length} {nullable}{default}"
                    )
                
                log(f"   ✅ Tabla descrita: {len(rows)} columnas")
                return [TextContent(
                    type="text",
                    text="\n".join(result)
                )]
                
            except Exception as e:
                log(f"   ❌ Error: {e}")
                return [TextContent(
                    type="text",
                    text=f"❌ Error al describir tabla: {str(e)}"
                )]
    
    elif name == "list_databases":
        log("   Ejecutando: list_databases")
        async with db_pool.acquire() as conn:
            rows = await conn.fetch("""
                SELECT datname
                FROM pg_database
                WHERE datistemplate = false
                ORDER BY datname
            """)
            
            databases = [row['datname'] for row in rows]
            log(f"   ✅ Bases de datos encontradas: {databases}")
            
            return [TextContent(
                type="text",
                text=f"Bases de datos disponibles:\n" + "\n".join(f"  • {db}" for db in databases)
            )]
    
    elif name == "execute_sql":
        query = arguments.get("query", "").strip()
        log(f"   Ejecutando SQL: {query[:100]}...")
        
        if not query:
            return [TextContent(
                type="text",
                text="❌ Error: La consulta SQL está vacía"
            )]
        
        async with db_pool.acquire() as conn:
            try:
                # Determinar si es una consulta que retorna datos
                query_upper = query.upper().strip()
                is_select = query_upper.startswith("SELECT") or "RETURNING" in query_upper
                
                if is_select:
                    rows = await conn.fetch(query)
                    log(f"   ✅ Query ejecutada: {len(rows)} filas retornadas")
                    
                    if not rows:
                        return [TextContent(
                            type="text",
                            text="✅ Consulta ejecutada exitosamente. No se encontraron resultados."
                        )]
                    
                    result = []
                    for row in rows:
                        result.append(dict(row))
                    
                    return [TextContent(
                        type="text",
                        text=f"✅ Consulta ejecutada exitosamente.\n\nResultados ({len(rows)} filas):\n\n{result}"
                    )]
                else:
                    status = await conn.execute(query)
                    log(f"   ✅ Comando ejecutado: {status}")
                    
                    return [TextContent(
                        type="text",
                        text=f"✅ Comando ejecutado exitosamente.\n\nEstado: {status}"
                    )]
                    
            except Exception as e:
                log(f"   ❌ Error SQL: {e}")
                return [TextContent(
                    type="text",
                    text=f"❌ Error al ejecutar SQL:\n{str(e)}"
                )]
    
    elif name == "send_email":
        log("   Ejecutando: send_email")
        
        to = arguments.get("to")
        subject = arguments.get("subject", "")
        body = arguments.get("body", "")
        cc = arguments.get("cc")
        bcc = arguments.get("bcc")
        html = arguments.get("html", False)
        
        if not to or not subject or not body:
            return [TextContent(
                type="text",
                text="❌ Error: Se requieren los campos 'to', 'subject' y 'body'"
            )]
        
        # Enviar email de forma sincrónica
        success, message = send_email(to, subject, body, cc, bcc, html)
        
        if success:
            return [TextContent(
                type="text",
                text=f"✅ {message}\n\nDestinatario(s): {to}\nAsunto: {subject}"
            )]
        else:
            return [TextContent(
                type="text",
                text=f"❌ {message}"
            )]
    
    elif name == "execute_sql_and_email":
        log("   Ejecutando: execute_sql_and_email")
        
        query = arguments.get("query", "").strip()
        to = arguments.get("to")
        subject = arguments.get("subject", "")
        custom_message = arguments.get("message", "")
        format_type = arguments.get("format", "html")
        cc = arguments.get("cc")
        bcc = arguments.get("bcc")
        
        if not query or not to or not subject:
            return [TextContent(
                type="text",
                text="❌ Error: Se requieren los campos 'query', 'to' y 'subject'"
            )]
        
        # Validar que sea una consulta SELECT
        if not query.upper().strip().startswith("SELECT"):
            return [TextContent(
                type="text",
                text="❌ Error: Esta herramienta solo acepta consultas SELECT"
            )]
        
        async with db_pool.acquire() as conn:
            try:
                # Ejecutar consulta
                rows = await conn.fetch(query)
                log(f"   ✅ Query ejecutada: {len(rows)} filas retornadas")
                
                # Formatear resultados
                if format_type == "html":
                    body = format_results_as_html(rows, query)
                    if custom_message:
                        body = f"<p>{custom_message}</p><hr>" + body
                    is_html = True
                else:
                    body = format_results_as_text(rows, query)
                    if custom_message:
                        body = custom_message + "\n\n" + body
                    is_html = False
                
                # Enviar email
                success, message = send_email(to, subject, body, cc, bcc, is_html)
                
                if success:
                    return [TextContent(
                        type="text",
                        text=f"✅ Consulta ejecutada y email enviado exitosamente!\n\n"
                             f"Registros encontrados: {len(rows)}\n"
                             f"Destinatario(s): {to}\n"
                             f"Asunto: {subject}\n"
                             f"Formato: {format_type.upper()}"
                    )]
                else:
                    return [TextContent(
                        type="text",
                        text=f"⚠️ Consulta ejecutada ({len(rows)} filas), pero error al enviar email:\n{message}"
                    )]
                    
            except Exception as e:
                log(f"   ❌ Error: {e}")
                return [TextContent(
                    type="text",
                    text=f"❌ Error al ejecutar consulta o enviar email:\n{str(e)}"
                )]
    
    log(f"   ❌ Herramienta desconocida: {name}")
    return [TextContent(
        type="text",
        text=f"❌ Herramienta desconocida: {name}"
    )]

async def main():
    """Función principal"""
    log("=" * 60)
    log("🚀 INICIANDO SERVIDOR MCP CON POSTGRESQL Y EMAIL")
    log("=" * 60)
    log("⚠️ ADVERTENCIA: Este servidor permite ejecutar CUALQUIER comando SQL")
    log("⚠️ Úsalo solo en entornos de desarrollo/prueba seguros")
    
    # Inicializar base de datos
    await init_db()
    
    log("\n" + "=" * 60)
    log("✅ SERVIDOR LISTO PARA RECIBIR CONEXIONES MCP")
    log("=" * 60)
    log(f"📄 Logs guardándose en: {LOG_FILE}")
    log(f"📧 Email configurado: {EMAIL_CONFIG['smtp_user']}")
    log("Esperando comandos del cliente MCP...\n")
    
    try:
        # Ejecutar servidor MCP
        async with stdio_server() as (read_stream, write_stream):
            log("📡 Conexión stdio establecida")
            await app.run(
                read_stream,
                write_stream,
                app.create_initialization_options()
            )
    except KeyboardInterrupt:
        log("\n\n⚠️ Interrupción manual detectada (Ctrl+C)")
    except Exception as e:
        log(f"\n\n❌ Error inesperado: {e}")
        import traceback
        log(traceback.format_exc())
    finally:
        # Limpiar recursos
        await close_db()
        log("\n👋 Servidor detenido\n")

if __name__ == "__main__":
    asyncio.run(main())