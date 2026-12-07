# Unit rule for VALUE in INFOTABLE.tsv

The SEC changed how it reports market value. According to the FORM13F readme, starting on January 3, 2023, market value is reported rounded to the nearest dollar. Before that date, it was reported in thousands of dollars. The readme does not specify the date type the test with Apple shows that FILING_DATE is the criterion.

The unit depends on the FILING_DATE of the submission, not on PERIODOFREPORT. In the Apple test, a report with PERIODOFREPORT 30-SEP-2019 that was filed on 31-MAR-2023 already reported VALUE in dollars. This shows that the reporting period does not decide the unit.

Therefore, the script multiplies VALUE by 1,000 when FILING_DATE is before January 3, 2023, and leaves VALUE unchanged when FILING_DATE is on or after that date.

The implied price per share (VALUE divided by SSHPRNAMT) was about 224 USD for the report with period 30-SEP-2019, which matches Apple's price at that time. Reports with the period 30-SEP-2019 presented in 2020 had an implied value of about 0.29 per share, which only makes sense if VALUE is in thousands.

## Update

The date rule is right for most filers, but some already reported VALUE in dollars before January 2023, so multiplying by 1,000 inflated them. `scripts/05b_fix_units_and_shares.py` checks each filing: if at least half of its rows have an implied price about 1,000 times the market price, the whole filing is divided by 1,000 (664 filings). The diagnosis is in `scripts/diagnostics/06c_check_value_scale.py`.
