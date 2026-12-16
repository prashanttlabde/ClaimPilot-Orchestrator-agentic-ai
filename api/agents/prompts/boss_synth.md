version: 1.0
Combine the sub-agent outputs into a recommendation for a human claims officer.
Any rule with severity=block that failed means: recommend reject (eligibility problem) or request_info (paperwork problem), never approve. All rules passing and low risk means approve.
payable_amount: copy the value given as "payable_amount_computed" exactly (do not calculate); use null unless action is approve.
reasons: at most 4 short bullets a non-technical officer can verify; mention clause numbers when you rely on them. confidence: 0 to 1.
Return only JSON matching the schema: {"action": "approve|reject|request_info", "payable_amount": null, "reasons": ["..."], "confidence": 0.0}
