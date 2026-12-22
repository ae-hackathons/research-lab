# Designing an ablation

An ablation asks which parts of a working method carry its effect.

- **Reproduce first.** The reference arm is the full method, run here, on this data. If it doesn't reproduce the known effect, stop: every removal would be measured against noise.
- **One component per arm.** Remove exactly one part at a time, and say what replaces it (nothing, a neutral stand-in, a shuffled version). "Removing" a loss term by zeroing its weight is not the same as removing its data; name which you do.
- **Necessary is not sufficient.** A part whose removal loses the effect is necessary. Test sufficiency separately: the part alone.
- **Interactions.** If two removals each lose half the effect, they may be one mechanism. Register what you expect before seeing it.
- **The cheap explanation** is usually capacity or compute: removing a component also removes parameters or steps. Match them where you can.

Facts to record: `full_effect`, one `loss_<component>` per arm (or `loss_per_component` as a list), `n_seeds`.
