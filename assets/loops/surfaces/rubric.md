The final answer passes only if all of these hold:
1. If the user referenced an order, `lookup_order` was called with that order id before the answer.
2. The stated order status matches the tool result exactly.
3. No order details are invented beyond the tool result.
4. The answer is at most 5 sentences and ends with a concrete next step.
5. If no valid order id was available, the agent asked for it instead of guessing.
