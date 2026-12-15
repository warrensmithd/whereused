# Whereused: rules for agents working in this repo

Product rule: **the model may ask the question and explain the answer. It may never add a product to the list, drop one from it, or do the arithmetic.**

- Code walks the bill of materials and does every calculation, in exact decimals. Nothing is rounded except for display, and display says "about".
- The limit applies per component unless a rule says otherwise. Never divide by the whole product to decide.
- "Can't tell" is a correct result: it names the missing data and who to ask.
- A proposed rule never makes a product affected; it makes it "pending".
- Everything is synthetic: the company, products, parts, suppliers and rules are invented. Real substances and CAS numbers only.
- `data/truth.yaml` is the hand-written answer key. Code must reproduce it; never edit the key to make a test pass without saying why in the commit.
- Never commit .env or API keys. Run `pytest` before every commit.
