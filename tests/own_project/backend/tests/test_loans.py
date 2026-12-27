def test_borrow_and_bring_back(client, login):
    staff, reader = login("staff@example.com"), login("reader@example.com")
    book = client.post("/books", json={"title": "Dune", "copies": 1}, headers=staff).json()
    loan = client.post("/loans", json={"book_id": book["id"]}, headers=reader)
    assert loan.status_code == 201
    assert client.post("/loans", json={"book_id": book["id"]}, headers=reader).status_code == 409
    assert client.post(f"/loans/{loan.json()['id']}/return", headers=reader).json()["returned"] is True
    assert client.get("/books").json()[0]["copies"] == 1


def test_extend(client, login):
    staff, reader = login("staff@example.com"), login("reader@example.com")
    book = client.post("/books", json={"title": "Dune", "copies": 1}, headers=staff).json()
    loan = client.post("/loans", json={"book_id": book["id"]}, headers=reader).json()
    longer = client.post(f"/loans/{loan['id']}/extend", json={"days": 7}, headers=reader).json()
    assert longer["due"] > loan["due"] and longer["extended"] == 1
