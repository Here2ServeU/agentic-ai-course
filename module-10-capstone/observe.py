# Module 10 · Phase 3 · observe.py — launch the Phoenix trace UI locally.
#
# Phoenix is open source, runs on YOUR machine, and needs no account and no key
# beyond OpenAI (Module 9, Path 2). Run this in one terminal to start the trace
# collector + dashboard at http://localhost:6006. Then, in a SECOND terminal,
# start the agent with tracing on:
#
#   export PHOENIX_TRACING=true
#   python sentinel_agent.py       # reload watches app files only, not venv/
#
# Every case you triage now shows up here as a span waterfall — the agent's
# reasoning, each tool call, tokens, latency, and the RAG retrieval.
#
# Install: pip install -r requirements-observability.txt
# Run:     python observe.py        then open http://localhost:6006

import phoenix as px

if __name__ == "__main__":
    session = px.launch_app()
    print(f"\nPhoenix is running. Open {session.url}")
    print("Now start the agent in another terminal with PHOENIX_TRACING=true,")
    print("triage a few cases at http://localhost:8000/docs, and watch the traces appear.")
    input("\nPress Enter to stop Phoenix and exit...")