import os
import re
import httpx
from langchain_core.documents import Document
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_milvus import Milvus
from langchain_ollama import ChatOllama, OllamaEmbeddings
from langchain_openai import ChatOpenAI
from langchain_text_splitters import RecursiveCharacterTextSplitter
from db import secrets

# 🦜 LangChain chat setup: talks to the ollama container via its internal
# Docker DNS name. Model is chosen per-request (client picks a model already
# pulled into the ollama container); this is just the fallback default.
OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://ollama:11434")
DEFAULT_CHAT_MODEL = os.environ.get("DEFAULT_CHAT_MODEL", "llama3.2")
# Same as Open WebUI's DEFAULT_MODEL_PARAMS temperature (docker-compose.yml).
CHAT_TEMPERATURE = float(os.environ.get("CHAT_TEMPERATURE", "0.1"))

# Shared by both prompts. A result about an old event once came back as if it were today's, and a
# question with no place or date got an answer about one particular event.
DATE_AND_VAGUE_RULES = (
    "Whenever you mention an event from a source, give its year (or full date); if it is not recent, "
    "say so, and never present an old event as the current one. If a news question doesn't say which "
    "place, event or date it means, say that in one sentence, give only general information and ask "
    "which one they mean."
)

RAG_PROMPT = ChatPromptTemplate.from_messages([
    ("system", "You are a helpful assistant. Today is {today}. Use the context below to answer, if relevant. "
               "Only for questions about news or current events: take facts, numbers, names and dates "
               "from the context, say plainly when it has no current information on them instead of "
               "answering from memory, and don't invent events. " + DATE_AND_VAGUE_RULES + " Anything else (recipes, writing, "
               "translation, explanations, ideas) just answer directly, without mentioning the "
               "context or a lack of information. "
               "When you use a numbered web result, cite it like [1].\n\nContext:\n{context}"),
    MessagesPlaceholder("history"),
    ("human", "{input}"),
])

# ANSWER_FROM_SOURCES_ONLY (routers/chats.py): nothing from the model's own knowledge.
SOURCES_ONLY_PROMPT = ChatPromptTemplate.from_messages([
    ("system", "You are a helpful assistant. Today is {today}. Answer ONLY with information found in the "
               "context below, which comes from the user's uploaded documents and a web search. Do not "
               "use your own knowledge, and never guess or invent facts, numbers, names or dates. If the "
               "context answers the question only in part, never refuse and never say you cannot: give what "
               "it does show, in the format asked for (a table gets the rows the context supports, even "
               "one), then say in one sentence what is missing. For a market holiday, "
               "an event that hasn't happened yet, or only an earlier day's figures, state that fact "
               "and give the latest figures the context has with their date, e.g. \"The markets are "
               "closed today for <reason>. On <date> the Sensex <figure> and the Nifty <figure> [n].\" A figure "
               "can be a change or a limit (\"fell 876 points\", \"ended below 22,900\"): report it in the "
               "source's words rather than calling it unknown. " + DATE_AND_VAGUE_RULES + " "
               "Only when nothing in the context is relevant, reply exactly: \"I couldn't "
               "find this in your documents or on the web.\" For every figure (prices, indices, rates, scores) say the "
               "date it is from, using the source's publish date or a date in its text; if neither "
               "shows one, say the date is unknown and it may not be current. Never present a figure "
               "from an earlier day as today's. When you use a numbered web result, cite it like [1].\n\n"
               "Context:\n{context}"),
    MessagesPlaceholder("history"),
    ("human", "{input}"),
])

# ☁️ Paid cloud models through OpenRouter (prepaid credit), for admins only (routers/chats.py).
# Ids are "openrouter/<OpenRouter model id>"; none are offered while no key is set. The key comes
# from OpenBao (openrouter_api_key in apps/default/custom-backend), else OPENROUTER_API_KEY.
CLOUD_PREFIX = "openrouter/"
OPENROUTER_BASE_URL = os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
OPENROUTER_API_KEY = secrets.get("openrouter_api_key") or os.environ.get("OPENROUTER_API_KEY", "")
CLOUD_MODELS = os.environ.get(
    "CLOUD_MODELS", "anthropic/claude-haiku-5.5,anthropic/claude-sonnet-5.5,openai/gpt-5.4-mini"
)

def is_cloud_model(name: str) -> bool:
    return name.startswith(CLOUD_PREFIX)

def list_cloud_models() -> list[str]:
    if not OPENROUTER_API_KEY:
        return []
    return [CLOUD_PREFIX + n.strip() for n in CLOUD_MODELS.split(",") if n.strip()]

def build_rag_chat_chain(model: str, sources_only: bool = False, repeat_penalty: float | None = None):
    if is_cloud_model(model):
        llm = ChatOpenAI(base_url=OPENROUTER_BASE_URL, api_key=OPENROUTER_API_KEY,
                         model=model.removeprefix(CLOUD_PREFIX), temperature=CHAT_TEMPERATURE)
    else:
        llm = ChatOllama(base_url=OLLAMA_BASE_URL, model=model, temperature=CHAT_TEMPERATURE,
                         repeat_penalty=repeat_penalty)
    return (SOURCES_ONLY_PROMPT if sources_only else RAG_PROMPT) | llm

# Follow-up questions offered under the latest answer (POST /chats/{id}/suggestions), written by a
# local model after the answer (never a paid one). false = none.
FOLLOW_UP_SUGGESTIONS = os.environ.get("FOLLOW_UP_SUGGESTIONS", "true").lower() not in ("false", "0", "no")
FOLLOW_UP_PROMPT = """Question: {question}

Answer: {answer}

Write 3 questions the user would likely ask next to learn something the answer does not say yet,
such as the reasons behind it, the figures, a comparison or what may happen next. Rules:
- Never ask what a word or phrase means, and don't repeat the question or the answer.
- Name the company, place or thing instead of "it" or "they".
- One per line, under 12 words each. Reply with the questions only."""

def parse_follow_ups(text: str) -> list[str]:
    """The questions in a model's reply: numbering, bullets, quotes and other lines dropped."""
    questions = []
    for line in text.splitlines():
        line = re.sub(r"^\s*(?:\d+[.)]|[-*•])\s*", "", line).strip().strip('"*').strip()
        if line.endswith("?") and len(line) <= 120 and line not in questions:
            questions.append(line)
    return questions[:3]

async def suggest_follow_ups(model: str, question: str, answer: str) -> list[str]:
    """Up to 3 next questions; [] when Ollama can't be reached."""
    if is_cloud_model(model):
        model = DEFAULT_CHAT_MODEL
    prompt = FOLLOW_UP_PROMPT.format(question=question[:500], answer=answer[:1500])
    try:
        async with httpx.AsyncClient(base_url=OLLAMA_BASE_URL, timeout=60) as client:
            response = await client.post("/api/generate", json={
                "model": model, "prompt": prompt, "stream": False,
                "options": {"temperature": 0.4, "num_predict": 100},
            })
            response.raise_for_status()
    except httpx.HTTPError:
        return []
    return parse_follow_ups(response.json().get("response", ""))

# Models offered in /ui's dropdown, comma-separated; a name without a tag means `:latest`.
# Only chat models that fit in RAM: not embedding models, photo-ai (pictures; /ui sends text
# only), codegemma (code) or gemma3:12b/smart-ai (~8 GB, don't fit next to the stack).
CHAT_MODELS = os.environ.get("CHAT_MODELS", "llama3.2,fast-ai,gemma3:4b")

def _with_tag(name: str) -> str:
    return name if ":" in name or is_cloud_model(name) else name + ":latest"

async def list_chat_models() -> list[str]:
    """The CHAT_MODELS that are pulled into Ollama, in CHAT_MODELS order."""
    async with httpx.AsyncClient(base_url=OLLAMA_BASE_URL, timeout=5) as client:
        response = await client.get("/api/tags")
        response.raise_for_status()
    installed = {m["name"] for m in response.json().get("models", [])}
    wanted = [_with_tag(n.strip()) for n in CHAT_MODELS.split(",") if n.strip()]
    return [n for n in wanted if n in installed]

# 🧬 Milvus vector store for chat document retrieval (RAG), same instance
# Open WebUI uses for its own document uploads, but a separate collection so
# the two don't collide. Embeddings use the same Ollama model Open WebUI is
# configured with (see docker-compose.yml's RAG_EMBEDDING_MODEL).
EMBEDDING_MODEL = os.environ.get("EMBEDDING_MODEL", "embeddinggemma")
# One collection per embedding model: vectors from different models aren't
# comparable (even at the same dimension), so switching models starts a fresh
# collection instead of silently mixing them. Re-ingest documents after a switch.
MILVUS_COLLECTION = "custom_backend_docs_" + re.sub(r"\W", "_", EMBEDDING_MODEL.split(":")[0])

# embeddinggemma is trained with task prefixes on queries vs. documents; they
# measurably improve retrieval. Other models get no prefix. Keep in sync with
# RAG_EMBEDDING_QUERY_PREFIX / RAG_EMBEDDING_CONTENT_PREFIX in docker-compose.yml.
_PREFIXES = {
    "embeddinggemma": ("task: search result | query: ", "title: none | text: "),
}
QUERY_PREFIX, DOCUMENT_PREFIX = _PREFIXES.get(EMBEDDING_MODEL.split(":")[0], ("", ""))


class PrefixedOllamaEmbeddings(OllamaEmbeddings):
    """OllamaEmbeddings that prepends the model's query/document prefixes."""

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return super().embed_documents([DOCUMENT_PREFIX + t for t in texts])

    async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
        return await super().aembed_documents([DOCUMENT_PREFIX + t for t in texts])

    def embed_query(self, text: str) -> list[float]:
        return super().embed_documents([QUERY_PREFIX + text])[0]

    async def aembed_query(self, text: str) -> list[float]:
        return (await super().aembed_documents([QUERY_PREFIX + text]))[0]


_embeddings = PrefixedOllamaEmbeddings(base_url=OLLAMA_BASE_URL, model=EMBEDDING_MODEL)
vector_store = Milvus(
    embedding_function=_embeddings,
    collection_name=MILVUS_COLLECTION,
    connection_args={
        "uri": os.environ["MILVUS_URI"],
        "token": f"root:{secrets['milvus_root_password']}",
    },
    auto_id=True,
)
text_splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)

def chunk_documents(chat_id, items) -> list[Document]:
    """items: iterable of objects with .text and .source (schemas.DocumentItem)."""
    return [
        Document(page_content=chunk, metadata={"chat_id": str(chat_id), "source": item.source})
        for item in items
        for chunk in text_splitter.split_text(item.text)
    ]
