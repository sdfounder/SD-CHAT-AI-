import asyncio
import json
import time
from unittest.mock import MagicMock, patch

import httpx

from app.ai.gemini_provider import GeminiProvider
from app.core.security import AuthenticatedUser
from app.schemas.chat_schemas import SendMessageRequest
from app.services.chat_service import ChatService
from app.services.context_service import ContextService


def test_gemini_provider_streams_first_chunk_immediately_and_reuses_client():
    """Vérifie l'absence de buffering initial sur le 1er chunk et la réutilisation du client HTTP."""
    async def _run():
        provider = GeminiProvider(api_key="test-key", model="gemini-3.8-flash")

        sse_lines = [
            'data: {"candidates": [{"content": {"parts": [{"text": "Salut"}]}}]}',
            'data: {"candidates": [{"content": {"parts": [{"text": " !"}]}, "finishReason": "STOP"}]}',
        ]

        class FakeResponse:
            status_code = 200

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            async def aiter_lines(self):
                for idx, line in enumerate(sse_lines):
                    if idx == 1:
                        await asyncio.sleep(0.06)
                    yield line

        fake_client = MagicMock(spec=httpx.AsyncClient)
        fake_client.is_closed = False
        fake_client.stream = MagicMock(return_value=FakeResponse())

        c1 = provider._get_http_client(httpx.Timeout(60.0, connect=10.0))
        c2 = provider._get_http_client(httpx.Timeout(60.0, connect=10.0))
        assert c1 is c2, "Le client httpx doit être réutilisé sur la même boucle asyncio"

        with patch.object(provider, "_get_http_client", return_value=fake_client):
            t0 = time.perf_counter()
            chunks = []
            t_first = None
            async for chunk in provider.stream_message([{"role": "user", "content": "Bonjour"}]):
                if t_first is None:
                    t_first = time.perf_counter() - t0
                chunks.append(chunk)

        assert chunks == ["Salut", " !"]
        assert t_first is not None and t_first < 0.04, f"Le 1er chunk a été bufferisé ({t_first:.3f}s)"

    asyncio.run(_run())


def test_context_service_does_not_block_on_summary_generation():
    """Vérifie que le résumé incrémental ne bloque jamais le TTFT du tour courant."""
    async def _run():
        fake_messages = [
            {"id": f"m{i}", "role": "user" if i % 2 == 0 else "assistant", "content": f"Message {i}"}
            for i in range(10)
        ]

        async def slow_summary(*args, **kwargs):
            await asyncio.sleep(0.5)
            return "Résumé généré en arrière-plan"

        fake_provider = MagicMock()
        with patch("app.services.context_service.ChatRepository.get_messages", return_value=fake_messages), \
             patch.object(ContextService, "_generate_summary_for_messages", side_effect=slow_summary), \
             patch("app.services.context_service.ChatRepository.update_context_summary"):
            t0 = time.perf_counter()
            ctx = await ContextService.prepare_context_messages(
                conversation_id="conv-1",
                user_id="user-1",
                ai_provider=fake_provider,
                conv={"id": "conv-1", "context_summary": None, "summary_until_message_id": None},
            )
            elapsed = time.perf_counter() - t0

        assert elapsed < 0.1, f"ContextService a bloqué sur la génération du résumé ({elapsed:.3f}s)"
        assert len(ctx) >= 6

    asyncio.run(_run())


def test_chat_service_short_long_markdown_and_error_handling():
    """Vérifie réponses courtes, longues multi-paragraphes Markdown, erreur IA et non-duplication."""
    async def _run():
        user = AuthenticatedUser(id="test-free-user", email="demo@sd-chat.ai")

        # 1. Réponse longue multi-paragraphes en français avec Markdown
        long_chunks = [
            "### Introduction\n\n",
            "Voici une analyse détaillée en **français**.\n\n",
            "1. Premier point essentiel.\n",
            "2. Deuxième point avec `code`.\n\n",
            "### Conclusion\n\nTout fonctionne parfaitement.",
        ]

        async def fake_long_stream(**kwargs):
            yield {"type": "init", "provider": "gemini", "model": "gemini-3.8-flash", "fallback_used": False}
            for c in long_chunks:
                await asyncio.sleep(0.005)
                yield {"type": "token", "content": c}
            yield {"type": "done", "provider": "gemini", "model": "gemini-3.8-flash", "fallback_used": False}

        saved_calls = []

        def fake_save_message(**kwargs):
            saved_calls.append(kwargs)
            return {"id": f"msg-{len(saved_calls)}"}

        req = SendMessageRequest(content="Explique en détail avec Markdown", model="gemini-3.8-flash")
        with patch("app.services.chat_service.ChatRepository.create_conversation", return_value={"id": "conv-md", "title": "Explique en détail"}), \
             patch("app.services.chat_service.ChatRepository.save_message", side_effect=fake_save_message), \
             patch("app.services.chat_service.ChatRepository.update_conversation"), \
             patch("app.services.chat_service.ai_gateway_router.route_stream", side_effect=fake_long_stream):
            events = []
            async for raw_line in ChatService.stream_chat(user, req, prefetched_plan="free"):
                events.append(json.loads(raw_line[6:].strip()))

        tokens = [e["token"] for e in events if e.get("token")]
        assert "".join(tokens) == "".join(long_chunks)
        assert events[-1]["done"] is True
        assert events[-1]["message_id"] == "msg-2"
        assert "perf" in events[-1]
        assert events[-1]["perf"]["ai_ttft_ms"] is not None
        assert len(saved_calls) == 2  # 1 user + 1 assistant, aucune duplication

        # 2. Gestion d'erreur fournisseur IA pendant le streaming
        async def failing_stream(**kwargs):
            yield {"type": "init", "provider": "gemini", "model": "gemini-3.8-flash", "fallback_used": False}
            raise RuntimeError("Service Gemini temporairement saturé (503)")

        err_saved = []
        with patch("app.services.chat_service.ChatRepository.create_conversation", return_value={"id": "conv-err", "title": "Test erreur"}), \
             patch("app.services.chat_service.ChatRepository.save_message", side_effect=lambda **kw: err_saved.append(kw) or {"id": "m-err"}), \
             patch("app.services.chat_service.ChatRepository.update_conversation"), \
             patch("app.services.chat_service.ai_gateway_router.route_stream", side_effect=failing_stream):
            err_events = []
            async for raw_line in ChatService.stream_chat(user, req, prefetched_plan="free"):
                err_events.append(json.loads(raw_line[6:].strip()))

        assert any(e.get("error") is True for e in err_events)
        assert err_events[-1]["done"] is True

    asyncio.run(_run())
