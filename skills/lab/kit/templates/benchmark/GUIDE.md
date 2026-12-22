# Building a benchmark

- **Construction procedure** in enough detail that someone else could rebuild it.
- **Frozen splits with hashes**, recorded as facts. The test split is never looked at during development.
- **Contamination check**: overlap with known training data and with the development split.
- **A validated instrument** to score it (cite an instrument experiment), and a **datasheet**: what it measures, what it doesn't, who made it, the license.
- **Baselines** should spread out: a benchmark where everything scores the same measures nothing.
