# Phase B code repair benchmark

The smaller pilot uses 12 worked repairs from four memory families, 20 calibration tasks from two families, and 30 evaluation tasks from three held-out families. Tasks within a family vary a parameter of the same repair template. Report outcomes by family as well as task because variants share a template.

Each task supplies a buggy function and a specification. Eight offline test cases score a single proposed repair. The expected values come from separate oracle implementations. The model prompt contains three worked examples from the memory split plus the task specification and buggy source. Evaluation cases and reference repairs stay on the scoring side.

The scorer accepts a restricted Python subset and runs each test in a fresh subprocess with an empty environment and temporary working directory. It rejects imports, attribute access, arbitrary calls, and subscript mutation. It bounds range size, iteration, arithmetic operands, CPU time, and wall time. This fixture harness is designed for small list and integer repairs. macOS rejected a process memory cap, so the harness uses these bounded operations and subprocess limits.

The frozen configuration uses the existing Gemini settings and a 4,096-byte demonstration ceiling shared by all arms. Bytes are the local size control. Phase C should record the realized prompt lengths and use matched replacements with comparable size. The proposed allocation is 130 first attempts plus 20 shared retries.

Run `.venv/bin/python scripts/repair_pilot/phase_b.py` to reproduce the verification record. It records source and fixture hashes, validates split separation, verifies the buggy and reference versions, and checks that forbidden syntax and over-budget iteration fail. The fixtures are locally reproducible synthetic data. Future model prompts must be built through the prompt function so reference answers and test cases stay outside evaluation prompts.
