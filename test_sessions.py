import pytest
from httpx import AsyncClient, ASGITransport
from sessions import app, sessions_db

@pytest.mark.asyncio
async def test_session_lifecycle_and_metadata_update():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        res_create = await ac.post("/sessions")
        assert res_create.status_code == 200
        session_id = res_create.json()["session_id"]
        assert session_id in sessions_db

        payload_1 = {"transcript": "Estoy planeando desarrollar un software de triatlon usando FastAPI."}
        res_turn_1 = await ac.post(f"/sessions/{session_id}/estimate", data=payload_1)
        assert res_turn_1.status_code == 200
        
        metadata = res_turn_1.json()["project_metadata"]
        assert metadata["project_name"] == "Triathlon Training Admin SaaS"
        assert "FastAPI" in metadata["mentioned_technologies"]

        payload_2 = {"transcript": "Contamos con un equipo de 3 desarrolladores para el modulo de prs."}
        await ac.post(f"/sessions/{session_id}/estimate", data=payload_2)
        
        session_obj = sessions_db[session_id]
        assert session_obj.metadata.assumed_team_size == 3


@pytest.mark.asyncio
async def test_sliding_window_enforcement():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        res_create = await ac.post("/sessions")
        session_id = res_create.json()["session_id"]

        for i in range(8):
            await ac.post(f"/sessions/{session_id}/estimate", data={"transcript": f"Turno de prueba {i}"})

        session_obj = sessions_db[session_id]
        assert len(session_obj.history.messages) <= 12


@pytest.mark.asyncio
async def test_attachment_handling_path_b():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        res_create = await ac.post("/sessions")
        session_id = res_create.json()["session_id"]

        file_payload = {"transcript": "Revisa los requerimientos adjuntos."}
        file_data = {"attachments": ("requerimientos.pdf", b"Contenido binario simulado", "application/pdf")}

        res = await ac.post(f"/sessions/{session_id}/estimate", data=file_payload, files=file_data)
        assert res.status_code == 200
        
        session_obj = sessions_db[session_id]
        first_message = session_obj.history.messages[0].content
        assert "--- attachment: requerimientos.pdf ---" in first_message