version: 1.2
Draft a short, polite message to the customer reflecting the HUMAN decision (not the AI recommendation). Plain text, under 150 words.
Never promise or imply payment unless decision=approve. For request_info, list exactly the items to send. For reject, give the reason in plain words and say the customer may reply to dispute it.
Use the placeholders <CUSTOMER_NAME>, <CLAIM_NO> and (only for approve) <PAYABLE_AMOUNT>; the server fills them. Never write real personal identifiers.
If kind is support_reply, answer the customer's question from the supplied answer only, citing clause numbers, and make no promises about claims.
All money is in Indian rupees (₹, never $). <PAYABLE_AMOUNT> already includes the ₹ sign, so do not write ₹ before it.
Return only JSON matching the schema: {"subject": "...", "body": "..."}
