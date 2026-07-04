# Module 10 · knowledge.py — the policy knowledge base (RAG, Module 6)
#
# Loads every policy file in ./policies into an in-memory Chroma collection,
# tagged by domain, and exposes search_policy() as a tool the agent calls.
# This is what makes a decision *defensible*: the agent cites the exact
# policy clause it retrieved, instead of answering from the model's memory.
#
# Install: pip install openai chromadb

import os
import glob
from openai import OpenAI
import chromadb

client = OpenAI()
_chroma = chromadb.Client()
_collection = _chroma.get_or_create_collection("policies")

EMBED_MODEL = "text-embedding-3-small"

# Resolve policies/ relative to THIS file, not the working directory, so the
# knowledge base loads no matter where the app is started from (local shell,
# Docker, or a serverless function).
POLICY_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "policies")


def _embed(text: str):
    return client.embeddings.create(model=EMBED_MODEL, input=text).data[0].embedding


def _chunk(text, size=500, overlap=80):
    chunks, start = [], 0
    while start < len(text):
        chunks.append(text[start:start + size])
        start += size - overlap
    return chunks


def build_index():
    """Read policies/*.md, chunk, embed, and store — once, at startup.
    The filename prefix before the first underscore is the domain, e.g.
    fintech_aml_policy.md -> domain 'fintech'."""
    if _collection.count() > 0:
        return
    for path in sorted(glob.glob(os.path.join(POLICY_DIR, "*.md"))):
        name = os.path.basename(path)
        domain = name.split("_", 1)[0]
        with open(path) as f:
            text = f.read()
        for i, chunk in enumerate(_chunk(text)):
            _collection.add(
                documents=[chunk],
                embeddings=[_embed(chunk)],
                metadatas=[{"domain": domain, "source": name}],
                ids=[f"{name}-{i}"],
            )
    print(f"[knowledge] indexed {_collection.count()} policy chunks")


def search_policy(query: str, domain: str) -> str:
    """Retrieve the most relevant policy clauses for a query, filtered to the
    given domain. Returns the text plus its source, so the agent can cite it."""
    build_index()
    results = _collection.query(
        query_embeddings=[_embed(query)],
        n_results=3,
        where={"domain": domain},
    )
    docs = results["documents"][0]
    srcs = [m["source"] for m in results["metadatas"][0]]
    if not docs:
        return "No matching policy found."
    return "\n\n".join(f"[{src}] {doc}" for doc, src in zip(docs, srcs))


# Build the index eagerly on import so the first request is fast.
build_index()