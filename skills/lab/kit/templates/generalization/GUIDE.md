# Designing a generalization test

- **Name the source result** (a supported claim and its facts) and the **target**: a model family, task or domain where it hasn't been tested.
- **Say why the target is a fair test.** A target where the instrument doesn't work, or where the effect has no room (a floor), tests nothing. Step 0 checks the instrument on the target.
- **Same recipe.** Change the target and nothing else; if the recipe must change (a chat template, a tokenizer), say how.
- **Count failures honestly.** The no-transfer detector counts failed attempts per claim; two failures narrow the claim's scope to where it held.
