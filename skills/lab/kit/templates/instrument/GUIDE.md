# Validating an instrument

An instrument is any measurement a claim will rest on: an LLM judge, a metric, a scorer, a classifier.

- **Hand labels first**: at least 50 items, labelled by someone who hasn't seen the instrument's output. Report agreement (accuracy, Cohen's kappa or correlation, chosen before labelling). The default bar is 0.8.
- **Floor and ceiling**: run the instrument on the arms you will compare. If any arm sits within 5% of a bound, the instrument can't show an effect there.
- **Value ties**: more than 20% identical values of a continuous measure usually means quantization or a default (the hackathon's 1.0000 self-check probabilities). Re-score at full precision.
- **Test-retest**: score the same items twice; the instrument should agree with itself.
- **Output**: a validated instrument that other experiments cite (`lab.py set EXXX cites E0YY`). It is not evidence for any claim, and the judge-unvalidated detector blocks claims that rely on an uncited judge.
