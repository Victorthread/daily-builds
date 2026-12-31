A customer comes back to a support chat and asks for the refund your assistant offered earlier. How much was it, they ask, and when does it land?

Take that as an example. Early in the chat, the assistant offered a refund of 42 for order 88142, a scuffed left shoe. Then the conversation wandered for a while. Delivery times. The same shoe in brown. Gift wrapping for a brother. By the time the customer returns to the refund, the chat has grown long.

Here is what happens next in plenty of real apps. A model does not remember your whole conversation. It sees what you send this time, inside a fixed budget of tokens. That budget is the context window. When the history outgrows it, something has to leave, and if nobody decided what leaves, the oldest messages usually fall off first.

In this example, the oldest messages are the order number and the refund promise. The gift wrapping survives. The promise does not. So the assistant answers like a stranger, the customer repeats themselves, and your shop looks like it went back on its word. Nobody wrote a bug. Nobody made a decision at all. That is the bug.

Jolmar is the small packer I built to make that decision out loud, before the window makes it quietly.

You mark the facts that must survive. System rules, the order number, the refund promise. Those are pinned, and Jolmar will not drop them to make room for small talk. If the pinned facts alone bust the budget, it refuses and names them, because shortening your rules should be a choice you make, not a side effect.

Room for the reply is reserved before history is packed, since a window stuffed full of history leaves the model no space to answer. The newest question always stays. Then the remaining room fills with the newest turns, questions and answers travelling together, while the oldest unpinned chat leaves first.

Where messages were dropped, a short marker stands in the gap and tells the model that earlier messages were omitted and not to assume their contents. And every dropped message shows up in a report with a reason, so when a user says your assistant forgot something, you can read exactly what left and why.

The honest limit sits in the README. The token count is an estimate, and real tokenisers differ by model, so Jolmar takes your own counter for production. Pinning is still your judgement call. Pin too little and promises fall off. Pin everything and nothing fits.

But that is the real lesson. Forgetting is often not a model failure. It is a packing decision nobody made. Decide what is protected, what is reserved, and what leaves first, and the assistant stops losing the one message the customer came back for.

Try it on the longest conversation your own app handles and read the report: github.com/Victorthread/daily-builds

#AI #SoftwareDevelopment #BuildInPublic
