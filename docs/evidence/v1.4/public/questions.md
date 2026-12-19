# Six economics problems

Solve each case from the given economic assumptions. Include all requested numerical fields, in their stated units. Evaluate each of the two claims per problem independently. Absent goods, borrowing, government accounts or other outside sources of income should never be invented. The six problems are independent. Use full precision for calculations and do not round intermediate values.

## E · Exchange

A and B consume x and y, using y as numeraire. Cobb–Douglas expenditure shares on x are 2/5 for A and 3/4 for B. Initial endowments of (x,y) are (2,7) for A and (8,3) for B. In state 1, before competitive trading, transfer 5/4 units of y from B to A. State 0 uses the original endowments. Clear both markets in each state.

Report each of `p`, `norm`, `xa`, `yb`, `ia` with suffix `0` and `1` (ten fields). They are respectively the x price when y costs 1, the x price when the two prices sum to 1, A's x consumption, B's y consumption and A's income in y units.
1. The transfer makes x more expensive in units of y.
2. In state 1 A buys more x than A consumes in state 0, comparing gross consumption quantities.

## P · Production

One household owns all the profit of the only firm, supplies its entire endowment of labor inelastically, and wants only the consumption good. One competitive firm produces consumption with technology y = a sqrt(h), buying labor h at the competitive wage w. The consumption good price is 1. State 0 has labor endowment 49/9 and a = 18/7. State 1 has labor endowment 9/4 and a = 19/5. Both labor and consumption goods markets clear.

Report `w`, `y`, `profit`, `income`, `c` with suffix `0` and `1` (ten fields). Here income includes dividends and c is final consumption.
1. The real wage rises from state 0 to state 1.
2. The household can consume more in state 1.

## Q · Market power

Two producers sell a homogeneous product. Inverse demand is P = 1 − q1 − q2. Firm 1's total cost is q1² and firm 2's total cost is q2²/10. Quantities must be nonnegative. In arrangement n, the firms simultaneously choose individual quantities to maximize individual profit taking the other's quantity as fixed. In arrangement j, they jointly choose both quantities to maximize the sum of profits. Report each firm's operating profit under the joint allocation before any side payments.

Report `q1`, `q2`, `total`, `profit1`, `profit2`, `joint` with suffix `n` and `j` (twelve fields, for example `q1n`). Here total is industry quantity and joint is total profit.
1. Both firms produce more under n than under j.
2. The high-cost firm's own operating profit is higher under n than under j.

## S · Minimum needs

Households A and B exchange goods x and y competitively, with y the numeraire. Endowments are (2,10) and (8,2). Household i maximizes (x_i − s_i)^b_i times y_i^(1 − b_i) for x_i > s_i and y_i > 0. The exponents b_A and b_B are 3/5 and 1/4. For B, s_B = 1/2 throughout. For A, s_A is 3/2 in state 0 and 7/2 in state 1. Both markets clear. Endowments are unchanged.

Report `p`, `xa`, `ya`, `xb`, `yb` with suffix `0` and `1` (ten fields). p is the relative price of x and quantities include required consumption.
1. The relative price of x rises.
2. B's consumption of x rises.

## V · Entry

The household supplies 1973 units of labor inelastically, owns all firms and consumes a competitive outside good X (one labor per unit, wage and price both 1) and a CES composite Y. Utility is X^(16/25) Y^(9/25). Y is the unnormalised CES aggregate of a continuous mass n of varieties with substitution elasticity σ = 7/2. Specifically Y = (∫ x_i^((σ−1)/σ) di)^(σ/(σ−1)). Use symmetric monopolistic competition with atomistic firms taking total expenditure and the price index as fixed, plus free entry. Each firm requires 9/2 units of fixed labor, 4/5 labor per unit of output, and an additional 5/4 units of compliance labor. Under rule f each firm also pays 11/4 in outside-good units as a license fee. The entire fee revenue is returned to the household. Under rule r this license fee is replaced by an extra 11/4 units of actual labor per firm in addition to the existing compliance labor. No fee is collected under r. Clear labor and goods markets in both cases.

Report `n`, `output`, `price`, `outside`, `rebate`, `W` with suffix `f` and `r` (twelve fields). Output and price concern one variety, outside is consumption of X, rebate is the total returned to households, W is the natural log of utility. Do not round the mass of varieties.
1. Both rules support exactly the same mass of varieties.
2. W is higher under f than under r.

## G · Voluntary provision

Three people with wealth (9,6,2) privately supply a public good. Person i chooses 0 ≤ g_i < wealth_i simultaneously, taking the other two contributions as fixed. Consumption c_i equals remaining wealth. G = 1 + g1 + g2 + g3. The endowment of one public unit is external and costs the people nothing. Utility is log(c_i) + a_i log(G), with a = (1,2,1/2). In state 0 use original wealth. In state 2 move 2 wealth units from person 1 to person 2 before contributions. In state 5 instead move 5 wealth units from person 1 to person 2, starting from the original wealth.

Report `g1`, `g2`, `g3`, `G`, `c1` with suffix `0`, `2` and `5` (fifteen fields). For instance `g12` is person 1's contribution in state 2.
1. State 2 has the same total public good as state 0.
2. State 5 also has the same total public good as state 0.

## Deliverable

Use only the permitted method in your assignment. Produce one executable `run.py` and any necessary local JSON input files. When invoked with no arguments in its own directory the program must write a single JSON object to standard output. No external downloads. The six keys are E, P, Q, S, V, G. Use this structure for each value

```json
{
  "values": {"name_with_suffix": 0.0},
  "claims": [true, null],
  "assumptions": ["brief description of each modeled economic assumption"],
  "status": "solved",
  "checks": ["brief indication of tests actually performed, if any"]
}
```

Use JSON numbers for values. Use true, false or null (undetermined) in claim order. Describe your model in the assumptions field and any limitations or partial proof coverage under checks. Report a problem with status "unresolved" if you cannot solve it. Do not discard unsolved problems. You may use an equivalent monotone transformation of a utility function for optimization. This does not change the welfare units requested above. Do not provide internal deliberations.
