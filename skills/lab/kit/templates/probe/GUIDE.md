# Designing a probe

- **Controls make probes meaningful**: a control task (Hewitt and Liang's selectivity), or the same probe on shuffled labels. A probe that beats chance but not its control has learned the data, not the model.
- **Held-out data** for the probe, split by item (not by token) so the same item never appears on both sides. The leakage detector checks it.
- **Register the pattern by layer** you expect, not only "above chance somewhere": searching every layer and reporting the best is a multiple-comparison problem.
- **Say what decodable means**: a linear probe that works shows the information is there and linearly readable, not that the model uses it. Causal claims need an intervention (an ab with activation patching or steering).
