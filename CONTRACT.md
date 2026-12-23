# Site contract

Every site follows these rules, so that every site can be tested in the same way.

## The app

- `app/main.py` has `create_app(db_path)`. It returns the FastAPI app and creates its own SQLite tables in the file `db_path`.
- The page is `app/static/index.html`: one plain HTML page with its CSS and JavaScript inside it. It is served at `/`.
- `POST /api/signup` takes JSON `email` and `password`. It returns status 201 and JSON with `token`.
- `POST /api/login` takes JSON `email` and `password`. It returns status 200 and JSON with `token`.
- `POST /api/logout` returns 204 and ends the session. The old token then gets 401.
- Logged-in requests send the header `Authorization: Bearer <token>`. Without a valid token they get 401.
- No outside services, no internet, no files from other websites.
- Importing `app.main` must not start a server or create a database.
- Only these packages are installed: Python 3.13 standard library, fastapi, pydantic, email-validator, python-multipart, httpx, pytest.

## The tests

- Tests are pytest files named `tests/test_*.py`. Every file works by itself and does not import other test files.
- Do not write a `conftest.py`. The referee supplies these fixtures:
  - `app`: a new app with an empty database.
  - `client`: a FastAPI `TestClient` for that app. If the site crashes, the response has status 500; the exception does not reach the test.
  - `new_user`: a function. `new_user()` signs up a new user and returns the login headers, ready for `client.get(url, headers=new_user())`. `new_user("a@example.com", "password")` picks the details.
  - `db_path`: the path of the SQLite file, for tests that must look at or prepare stored data.
- The referee runs each file in Docker, with no internet and a time limit. It gives one result:
  - `pass`: the behaviour is correct.
  - `fail`: the test ran and an `assert` failed. This proves a bug.
  - `invalid`: the test crashed, was skipped, could not start, timed out or contains no test. This proves nothing.
- So a bug test must `assert` the correct behaviour, and fail while the bug exists.
