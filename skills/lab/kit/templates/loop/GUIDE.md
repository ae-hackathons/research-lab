# Designing a loop experiment

Loops: self-training, selection, distillation chains, evolution of prompts or policies.

- **Fix the number of generations** and what each generation keeps (top k by score, a threshold, a sample).
- **A random-keep arm** of the same size is the control that decides: it separates what the keep step selects from what any generation changes.
- **Selection versus transmission**: within a generation, how much does the keep step favor the trait (the selection differential)? Across generations, how much of it is passed on? The Price equation splits these; report both.
- **Watch for drift and collapse**: the measure itself can drift across generations (a judge trained on earlier outputs). Re-validate the instrument at the last generation.
- **Shrinking effects** across generations are a dead-end signal, not noise to average away.
