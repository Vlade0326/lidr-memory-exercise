import uuid
import jinja2
from typing import List, Dict, Optional
from pydantic import BaseModel, Field
from fastapi import FastAPI, HTTPException, UploadFile, File, Form

# --- 1. MODELOS DE DATOS & PYDANTIC (Pasos 1 & 4) ---

class Message(BaseModel):
    role: str  # 'system', 'user', 'assistant'
    content: str

class ProjectMetadata(BaseModel):
    project_name: Optional[str] = Field(default=None, description="Nombre del proyecto")
    assumed_team_size: Optional[int] = Field(default=None, description="Tamaño estimado del equipo")
    mentioned_technologies: List[str] = Field(default_factory=list, description="Tecnologías mencionadas")
    agreed_scope: Optional[str] = Field(default=None, description="Alcance o requerimientos acordados")


# --- 2. GESTIÓN DEL HISTORIAL CON VENTANA DESLIZANTE POR PARES (Paso 5) ---

class ConversationHistory:
    """
    Maneja el historial de la conversación. Un turno equivale a un par (user + assistant).
    Mantiene el sistema rápido descartando los pares más antiguos si se supera MAX_TURNS.
    """
    def __init__(self, max_turns: int = 6):
        self.max_turns = max_turns
        self.messages: List[Message] = []

    def add_message(self, role: str, content: str):
        self.messages.append(Message(role=role, content=content))
        self._enforce_sliding_window()

    def _enforce_sliding_window(self):
        max_messages = self.max_turns * 2
        while len(self.messages) > max_messages:
            if len(self.messages) >= 2:
                self.messages.pop(0)  # Remueve el 'user' más antiguo
                self.messages.pop(0)  # Remueve el 'assistant' más antiguo
            else:
                self.messages.pop(0)

    def to_messages_list(self, system_prompt: str) -> List[Dict[str, str]]:
        full_list = [{"role": "system", "content": system_prompt}]
        for msg in self.messages:
            full_list.append({"role": msg.role, "content": msg.content})
        return full_list


class Session:
    def __init__(self, session_id: str):
        self.session_id: str = session_id
        self.metadata: ProjectMetadata = ProjectMetadata()
        self.history: ConversationHistory = ConversationHistory(max_turns=6)


# --- 3. PLANTILLA JINJA2 PARA EL INDICADOR DEL SISTEMA (Paso 4) ---

SYSTEM_PROMPT_TEMPLATE = """
Eres un asistente experto en estimación e ingeniería de software. Tu objetivo es guiar al usuario para definir el alcance de su proyecto.

{% if metadata_block %}
<project_metadata>
{{ metadata_block }}
</project_metadata>
{% endif %}

Responde siempre de manera concisa y profesional.
"""

def render_system_prompt(metadata: ProjectMetadata) -> str:
    template = jinja2.Template(SYSTEM_PROMPT_TEMPLATE)
    has_data = any([
        metadata.project_name,
        metadata.assumed_team_size,
        metadata.mentioned_technologies,
        metadata.agreed_scope
    ])
    
    metadata_block = ""
    if has_data:
        metadata_block = (
            f"Nombre del proyecto: {metadata.project_name or 'Desconocido'}\n"
            f"Tamaño del equipo: {metadata.assumed_team_size or 'Desconocido'}\n"
            f"Tecnologías: {', '.join(metadata.mentioned_technologies) if metadata.mentioned_technologies else 'Ninguna'}\n"
            f"Alcance acordado: {metadata.agreed_scope or 'Pendiente'}"
        )
    return template.render(metadata_block=metadata_block)


# --- DB VOLÁTIL EN MEMORIA ---
"""
DOCUMENTACIÓN DE VOLATILIDAD EN FASE DE DESARROLLO (Docstring):
Aceptamos mantener el estado de las sesiones en un diccionario (`sessions_db`) dentro de 
la memoria RAM debido a que priorizamos la validación inmediata de la lógica de 
la ventana deslizante y la extracción estructurada de metadatos sin la sobrecarga de Redis o SQL.
"""
sessions_db: Dict[str, Session] = {}


# --- 4. PIPELINE DE EXTRACCIÓN (Paso 4 - Extractor de LLM) ---

async def run_llm_extractor_and_update(session: Session, new_turn_text: str):
    text_lower = new_turn_text.lower()
    if "triatlon" in text_lower or "fitness" in text_lower:
        session.metadata.project_name = "Triathlon Training Admin SaaS"
    if "python" in text_lower or "fastapi" in text_lower:
        if "Python" not in session.metadata.mentioned_technologies:
            session.metadata.mentioned_technologies.append("Python")
        if "FastAPI" not in session.metadata.mentioned_technologies:
            session.metadata.mentioned_technologies.append("FastAPI")
    if "3 desarrolladores" in text_lower or "3 personas" in text_lower:
        session.metadata.assumed_team_size = 3
    if "modulo de prs" in text_lower or "graficas" in text_lower:
        session.metadata.agreed_scope = "Dashboard de progreso, visualización de PRs y gestión de atletas."


# --- 5. SERVICIO API CON FASTAPI (Pasos 2 & 3) ---

app = FastAPI(title="LIDR Conversational Memory Service")

@app.post("/sessions")
async def create_session():
    session_id = str(uuid.uuid4())
    sessions_db[session_id] = Session(session_id=session_id)
    return {"session_id": session_id}


@app.post("/sessions/{session_id}/estimate")
async def estimate(
    session_id: str,
    transcript: str = Form(...),
    attachments: Optional[List[UploadFile]] = File(default=None)
):
    if session_id not in sessions_db:
        raise HTTPException(status_code=404, detail="Session not found")
        
    session = sessions_db[session_id]
    
    # --- CAMINO B: Procesamiento y concatenación de Adjuntos ---
    final_payload = transcript
    if attachments:
        for file in attachments:
            await file.read()
            extracted_text = f"[Texto extraído del archivo estructurado {file.filename}]" 
            final_payload += f"\n\n--- attachment: {file.filename} ---\n{extracted_text}"

    session.history.add_message(role="user", content=final_payload)
    current_system_prompt = render_system_prompt(session.metadata)
    messages_for_llm = session.history.to_messages_list(current_system_prompt)
    
    ai_response = f"Entendido. He procesado tu solicitud. Historial: {len(session.history.messages)} mensajes."
    session.history.add_message(role="assistant", content=ai_response)
    
    await run_llm_extractor_and_update(session, final_payload)
    
    return {
        "response": ai_response,
        "project_metadata": session.metadata
    }