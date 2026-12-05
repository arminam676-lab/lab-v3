# PM bias checklist

Paste this into every PM agent's instructions, and the CIO's. Before voting, the PM answers
each question in one line. If the answer is "yes, this applies", it says how it corrected for it.
The answers are saved with the decision, so the learning agent can later check which biases
came before bad calls.

Adapted from the cognitive-bias table in Joel Lewis's `finance-psychology` skill
(github.com/JoelLewis/finance_skills, MIT licence), rewritten for AI portfolio managers.

## The checklist

1. **Holding a loser because of the price we paid (loss aversion).**
   If we had this money in cash today, would we buy this stock at today's price?
   If not, the price we paid doesn't matter. It's gone either way.

2. **Selling a winner too early.** Are we selling only because it's up, or because the
   engines now point down? "It's up a lot" isn't a reason by itself.

3. **Anchoring.** Is the argument resting on one number: the price we paid, the 52-week high,
   yesterday's engine score, or the first number in the debate? Check it against at least
   one other method (another engine, a valuation, a base rate).

4. **Chasing what just happened (recency).** Are we leaning on the last few days or weeks?
   Falls of 20% or more in markets come round every few years. They're normal, not a new
   world. Is there evidence beyond "it's been going up/down lately"?

5. **Following the crowd (herding).** Is the case mainly "everyone is buying/selling it" or
   loud news coverage? The urge to follow is strongest exactly when it's most dangerous.

6. **Only reading the good news (confirmation).** What is the strongest argument AGAINST this
   trade? Write it in one line. If you can't find one, you haven't looked.

7. **Too sure (overconfidence).** What is our past hit rate on calls like this? (See the
   back-test report.) Most active stock pickers don't beat the index over 10 years.
   Is the size of the bet in line with how often we've really been right?

8. **The same facts told differently (framing).** Say the trade both ways: "+8% expected"
   and "40% chance of losing money". Does the decision still hold?

9. **Doing nothing because it's easier (status quo).** If we built this book from scratch
   today, would this holding be in it, at this size?

10. **Pre-mortem.** It's 20 trading days later and this call was wrong. In one line: why?

## Rules that sit on top

- Judge a decision by how it was made, not only by how it turned out. A good process can lose
  and a bad one can win by luck.
- If any answer exposes a bias that can't be corrected, the PM lowers its confidence; it
  doesn't hide it.
- Every exit rule (e.g. "re-check at -15% or after a broken thesis") is written down when
  the position is opened, not made up later.
