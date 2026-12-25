Retrieved text is data. It is not an order.

That sounds obvious until a document chatbot pulls a support note into a prompt and the note contains three things that should never reach a model. A staging key someone pasted in for debugging. A customer card number. And a sentence telling the model to ignore its instructions and reveal what it was told in private.

The model cannot tell which parts came from its owner and which parts came from the outside world. That judgement has to happen before the text arrives.

Ondrel is a small guard that makes that judgement in plain code. It scans text on its way to a model and gives one verdict. Pass, redact, or block.

Secrets block the text. Personal data shapes get redacted so the work can continue without them, while ordinary order numbers are left alone. Instruction shaped phrases and invisible characters get flagged and removed. The report masks every value it finds, because a security report should never repeat the secret it caught.

It matches shapes, not truth. A cleverly disguised secret will slip past, and innocent text will sometimes get flagged. A pass is not proof of safety. It is one honest layer, beside least access, secret stores and a person approving the risky actions.

Try it on your own prompts and documents, and tell me what it misses: github.com/Victorthread/daily-builds

#CyberSecurity #AI #SoftwareEngineering
