import asyncio
import json
import os
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

# Cargar variables de entorno desde archivo .env
try:
    from dotenv import load_dotenv
    load_dotenv()  # Carga el archivo .env
    print("✅ Variables de entorno cargadas desde .env")
except ImportError:
    print("⚠️  Instala python-dotenv para usar archivo .env: pip install python-dotenv")
except Exception as e:
    print(f"⚠️  No se pudo cargar .env: {e}")

# ============================================================================
# CONFIGURACIÓN DEL LLM - Gemini API
# ============================================================================

LLM_PROVIDER = "gemini"
LLM_API_KEY = os.getenv("GEMINI_API_KEY", "")
LLM_MODEL = "gemini-2.5-flash"  # Modelo más reciente y rápido
LLM_API_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{LLM_MODEL}:generateContent"






# Otras opciones disponibles:
# LLM_MODEL = "gemini-2.5-pro"  # Más potente (1M tokens)
# LLM_MODEL = "gemini-2.5-flash-lite"  # Más ligero y rápido
# LLM_MODEL = "gemini-2.0-flash"  # Versión anterior estable

# ============================================================================

async def call_llm(messages, tools_info):
    """Llama al LLM Gemini con soporte para conversación"""
    import aiohttp
    
    # Construir el prompt del sistema con información de las herramientas
    system_prompt = f"""Eres un asistente que ayuda a usuarios a interactuar con una base de datos PostgreSQL y enviar correos mediante herramientas MCP.

Herramientas disponibles:
{json.dumps(tools_info, indent=2)}

Tu trabajo es:
1. Entender lo que el usuario quiere hacer en lenguaje natural
2. Decidir qué herramienta(s) usar
3. Responder en formato JSON con esta estructura:
{{
    "tool": "nombre_de_la_herramienta",
    "arguments": {{"clave": "valor"}},
    "explanation": "explicación breve de lo que vas a hacer"
}}

Si el usuario hace una pregunta general o conversación, responde:
{{
    "tool": null,
    "explanation": "tu respuesta conversacional"
}}

Ejemplos:
- "qué tablas hay?" → {{"tool": "list_tables", "arguments": {{}}, "explanation": "Voy a listar todas las tablas"}}
- "describe la tabla usuarios" → {{"tool": "describe_table", "arguments": {{"table_name": "usuarios"}}, "explanation": "Voy a describir la estructura de la tabla usuarios"}}
- "muéstrame todos los usuarios activos" → {{"tool": "execute_sql", "arguments": {{"query": "SELECT * FROM usuarios WHERE activo = true"}}, "explanation": "Voy a consultar los usuarios activos"}}
- "crea una tabla llamada productos" → {{"tool": "execute_sql", "arguments": {{"query": "CREATE TABLE productos (id SERIAL PRIMARY KEY, nombre TEXT, precio DECIMAL)"}}, "explanation": "Voy a crear la tabla productos"}}
- "envía un correo a juan@empresa.com con asunto 'Hola' y mensaje 'Bienvenido'" → {{"tool": "send_email", "arguments": {{"to": "juan@empresa.com", "subject": "Hola", "body": "Bienvenido"}}, "explanation": "Voy a enviar el correo a Juan"}}
- "envíame por correo los usuarios de la tabla usuarios a gerente@empresa.com" → {{"tool": "execute_sql_and_email", "arguments": {{"query": "SELECT * FROM usuarios", "to": "gerente@empresa.com", "subject": "Lista de Usuarios", "format": "html"}}, "explanation": "Voy a consultar los usuarios y enviarlos por correo en formato HTML"}}
- "lista las bases de datos" → {{"tool": "list_databases", "arguments": {{}}, "explanation": "Voy a listar todas las bases de datos disponibles"}}
- "hola" → {{"tool": null, "explanation": "¡Hola! Puedo ayudarte con PostgreSQL y envío de correos. ¿Qué necesitas?"}}

REGLAS IMPORTANTES:
- Para enviar resultados de SQL por correo, usa execute_sql_and_email (incluye query, to, subject y opcionalmente format, message, cc, bcc)
- Para correos simples sin consultas SQL, usa send_email
- Para consultas SQL sin enviar correo, usa execute_sql
- Siempre valida que las consultas SQL sean correctas antes de ejecutarlas
- Si el usuario pide múltiples destinatarios, conviértelos en array: ["email1", "email2"]

IMPORTANTE: Responde SOLO con el JSON, sin texto adicional."""

    # Convertir mensajes al formato de Gemini
    gemini_contents = []
    
    # Agregar el system prompt como primer mensaje del usuario
    gemini_contents.append({
        "role": "user",
        "parts": [{"text": system_prompt}]
    })
    gemini_contents.append({
        "role": "model",
        "parts": [{"text": "Entendido. Responderé en formato JSON según las instrucciones."}]
    })
    
    # Agregar mensajes de la conversación
    for msg in messages:
        role = "user" if msg["role"] == "user" else "model"
        gemini_contents.append({
            "role": role,
            "parts": [{"text": msg["content"]}]
        })
    
    # Construir payload para Gemini
    payload = {
        "contents": gemini_contents,
        "generationConfig": {
            "temperature": 0.3,
            "maxOutputTokens": 1000,
            "topP": 0.8,
            "topK": 10
        }
    }
    
    # URL con la API key como parámetro
    url_with_key = f"{LLM_API_URL}?key={LLM_API_KEY}"
    
    headers = {
        "Content-Type": "application/json"
    }
    
    async with aiohttp.ClientSession() as session:
        async with session.post(url_with_key, json=payload, headers=headers) as response:
            if response.status != 200:
                error_text = await response.text()
                raise Exception(f"Error Gemini API: {response.status} - {error_text}")
            
            result = await response.json()
            
            # Extraer el texto de la respuesta de Gemini
            if "candidates" in result and len(result["candidates"]) > 0:
                candidate = result["candidates"][0]
                if "content" in candidate and "parts" in candidate["content"]:
                    return candidate["content"]["parts"][0]["text"]
            
            raise Exception(f"Respuesta inesperada de Gemini: {result}")


async def main():
    """Cliente MCP con interpretación de lenguaje natural via LLM"""
    
    # Ruta al servidor MCP
    server_script = "mcp_server.py"
    
    print("=" * 70)
    print("🤖 CLIENTE MCP INTELIGENTE CON GEMINI AI")
    print("   PostgreSQL + Correo Electrónico")
    print("=" * 70)
    print(f"🔧 Proveedor LLM: GEMINI")
    print(f"🧠 Modelo: {LLM_MODEL}")
    print(f"📡 Conectando al servidor MCP: {server_script}")
    print("=" * 70)
    print()
    
    # Verificar API key
    if not LLM_API_KEY:
        print("❌ ERROR: No se configuró la API key de Gemini")
        print(f"\n📝 Solución:")
        print(f"   1. Ve a https://ai.google.dev/ y obtén tu API key")
        print(f"   2. Crea un archivo .env en este directorio")
        print(f"   3. Agrega tu API key:")
        print(f"      GEMINI_API_KEY=tu-api-key-aqui")
        print(f"   4. Instala python-dotenv:")
        print(f"      pip install python-dotenv")
        print(f"\n   O configura la variable de entorno manualmente:")
        print(f"   export GEMINI_API_KEY=tu-api-key-aqui\n")
        return
    
    # Configurar parámetros del servidor
    server_params = StdioServerParameters(
        command="python",
        args=[server_script],
    )
    
    try:
        async with stdio_client(server_params) as (read, write):
            async with ClientSession(read, write) as session:
                
                # Inicializar sesión
                print("🔄 Inicializando sesión MCP...")
                await session.initialize()
                print("✅ Sesión MCP inicializada\n")
                
                # Obtener herramientas disponibles
                tools_response = await session.list_tools()
                tools = tools_response.tools
                
                # Preparar información de herramientas para el LLM
                tools_info = []
                for tool in tools:
                    tools_info.append({
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.inputSchema
                    })
                
                print("🛠️  Herramientas MCP disponibles:")
                for tool in tools:
                    print(f"   • {tool.name}: {tool.description}")
                print()
                
                # Historial de conversación
                conversation_history = []
                
                print("=" * 70)
                print("💬 Chatea en lenguaje natural. Escribe 'salir' para terminar.")
                print("=" * 70)
                print("\n📚 Ejemplos de comandos:")
                print("   • 'muéstrame todas las tablas'")
                print("   • 'describe la tabla usuarios'")
                print("   • 'crea una tabla llamada productos con id y nombre'")
                print("   • 'consulta todos los usuarios activos'")
                print("   • 'envía un correo a juan@empresa.com'")
                print("   • 'envíame los usuarios por correo a gerente@empresa.com'")
                print("   • 'lista las bases de datos disponibles'")
                print("=" * 70)
                print()
                
                while True:
                    # Input del usuario
                    user_input = input("Tú: ").strip()
                    
                    if not user_input:
                        continue
                    
                    if user_input.lower() in ['salir', 'exit', 'quit', 'bye']:
                        print("\n👋 ¡Hasta luego!")
                        break
                    
                    # Comandos especiales
                    if user_input.lower() == 'ayuda':
                        print("\n📖 COMANDOS DISPONIBLES:")
                        print("   • Consultas SQL: 'muéstrame los datos de X', 'busca usuarios activos'")
                        print("   • Gestión DB: 'lista tablas', 'describe tabla X', 'crea tabla X'")
                        print("   • Correos: 'envía correo a X@X.com', 'manda resultados por correo'")
                        print("   • General: 'ayuda', 'herramientas', 'salir'")
                        print()
                        continue
                    
                    if user_input.lower() == 'herramientas':
                        print("\n🛠️  HERRAMIENTAS DISPONIBLES:")
                        for tool in tools:
                            print(f"   • {tool.name}")
                            print(f"     {tool.description}")
                        print()
                        continue
                    
                    # Agregar mensaje del usuario al historial
                    conversation_history.append({
                        "role": "user",
                        "content": user_input
                    })
                    
                    try:
                        # Llamar al LLM para interpretar la intención
                        print("\n🤔 Pensando...", end=" ", flush=True)
                        llm_response = await call_llm(conversation_history, tools_info)
                        print("✓")
                        
                        # Parsear respuesta del LLM
                        try:
                            # Limpiar la respuesta (remover markdown si existe)
                            llm_response_clean = llm_response.strip()
                            if llm_response_clean.startswith("```"):
                                # Remover bloques de código markdown
                                lines = llm_response_clean.split("\n")
                                llm_response_clean = "\n".join(lines[1:-1])
                            
                            decision = json.loads(llm_response_clean)
                        except json.JSONDecodeError:
                            print(f"❌ Error: Gemini no devolvió JSON válido")
                            print(f"   Respuesta: {llm_response[:200]}")
                            continue
                        
                        # Mostrar explicación
                        print(f"🤖 {decision.get('explanation', 'Sin explicación')}")
                        
                        # Ejecutar herramienta si es necesario
                        if decision.get("tool"):
                            tool_name = decision["tool"]
                            tool_args = decision.get("arguments", {})
                            
                            print(f"⚙️  Ejecutando: {tool_name}")
                            if tool_args:
                                # Mostrar argumentos de forma más legible
                                if "query" in tool_args and len(tool_args["query"]) > 60:
                                    print(f"   Query: {tool_args['query'][:60]}...")
                                elif "query" in tool_args:
                                    print(f"   Query: {tool_args['query']}")
                                
                                if "to" in tool_args:
                                    print(f"   Destinatario(s): {tool_args['to']}")
                                if "subject" in tool_args:
                                    print(f"   Asunto: {tool_args['subject']}")
                            
                            # Llamar a la herramienta MCP
                            result = await session.call_tool(tool_name, tool_args)
                            
                            # Mostrar resultado
                            print("\n" + "=" * 70)
                            print("📊 RESULTADO:")
                            print("=" * 70)
                            for content in result.content:
                                print(content.text)
                            print("=" * 70)
                            
                            # Agregar resultado al historial
                            result_text = "\n".join([c.text for c in result.content])
                            conversation_history.append({
                                "role": "assistant",
                                "content": f"{decision['explanation']}\n\nResultado: {result_text}"
                            })
                        else:
                            # Solo conversación, agregar al historial
                            conversation_history.append({
                                "role": "assistant",
                                "content": decision["explanation"]
                            })
                        
                        print()
                        
                    except Exception as e:
                        print(f"\n❌ Error: {e}")
                        print()
                        # No agregar al historial si hubo error
                        conversation_history.pop()  # Remover el último mensaje del usuario
    
    except KeyboardInterrupt:
        print("\n\n⚠️  Interrumpido por el usuario")
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    # Instalar dependencias si no existen
    missing_deps = []
    
    try:
        import aiohttp
    except ImportError:
        missing_deps.append("aiohttp")
    
    try:
        from dotenv import load_dotenv
    except ImportError:
        missing_deps.append("python-dotenv")
    
    if missing_deps:
        print(f"📦 Instalando dependencias: {', '.join(missing_deps)}...")
        import subprocess
        subprocess.check_call(["pip", "install"] + missing_deps)
        print("✅ Dependencias instaladas\n")
    
    asyncio.run(main())