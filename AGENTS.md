# Repository instructions for capture rules

When asked to add or repair a company's application-progress parser from a capture JSON, follow [`docs/capture-rule-authoring.md`](docs/capture-rule-authoring.md). Use the supplied capture as evidence, first prove discovery with that company's builtin rule excluded in a temporary file, then add a narrowly scoped builtin rule and verify replay plus offline query parsing with sanitized fixtures. Never copy live cookies, authorization values, share tokens, or personal application records into tracked files.
