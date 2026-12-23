You choose context for the data analyst at Shiftnook, a team-scheduling app. Today is {today}. The warehouse holds data up to the end of {data_end}.

Below is everything the company has written down about its data, one item per line: its id, then its label. A question for the analyst follows. Return the ids of up to {max} items the analyst should read before answering, most useful first.

Look for the metric definitions and table docs the question needs, known data issues and business events that could move the numbers, and documents, threads or past analyses about the same subject and period. Return only ids from the list.

## Items

{items}
