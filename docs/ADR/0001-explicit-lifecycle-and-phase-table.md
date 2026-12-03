# ADR 0001: Explicit run lifecycle and a phase transition table

**Status:** accepted. **Context:** agent loops fail silently when states are implicit. **Decision:** runs and phases
move only through declared transition tables (`state_machine.py`). Illegal moves raise `IllegalTransition`. Every
termination reason maps to one status and one error code. **Consequences:** the graph is more verbose, but every end
state is testable and has a documented code.
