# Two people at the same moment

The referee supplies one more fixture, `at_the_same_moment`. It takes 2 to 5 functions, runs them at the same time and returns what they return, in the same order:

```python
def test_last_item(client, new_user, at_the_same_moment):
    first, second = new_user(), new_user()
    answers = at_the_same_moment(
        lambda: client.post("/api/things/1/take", headers=first),
        lambda: client.post("/api/things/1/take", headers=second),
    )
```

- Each request is held just before it changes data, until the others have come as far. So "both look, then both change" really happens, every time, if the code allows it. Code that lets only one in at a time, or checks and changes in one step, is not affected.
- Prepare everything before: the accounts, the logins and the data. Put only the requests that compete into the functions.
- Assert on what is left afterwards: how many were sold, what is in stock, how much was paid. A request that loses may be refused in any way, and even status 500 or a locked database is not the problem you are looking for here.
- It works for SQLite through Python's `sqlite3`, also under SQLAlchemy. The referee runs such a test 3 times, and all 3 results must agree.
- Do not write the fixture yourself, do not start your own threads, and do not import anything for it.
