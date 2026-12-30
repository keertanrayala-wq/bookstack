from conftest import register, staff

def make_book(client, headers, copies=1):
    r = client.post("/staff/books", headers=headers, json={"isbn":"978-1", "title":"Algorithms", "author":"A. Author", "department":"CSE", "copies":copies})
    assert r.status_code == 201
    return r.json()

def test_catalog_and_borrow_return_history(client):
    student = register(client)
    librarian = staff(client)
    book = make_book(client, librarian)
    assert client.get("/books", params={"q":"Algorithm", "available":True}).json()[0]["available_copies"] == 1
    loan = client.post(f"/books/{book['id']}/borrow", headers=student)
    assert loan.status_code == 201
    assert client.get("/books/{book_id}".format(book_id=book["id"])).json()["available_copies"] == 0
    assert client.post(f"/books/{book['id']}/borrow", headers=student).status_code == 409
    assert len(client.get("/me/loans", headers=student).json()) == 1
    assert client.post(f"/loans/{loan.json()['id']}/return", headers=student).status_code == 200
    assert client.get("/me/loans", headers=student).json() == []
    assert len(client.get("/me/loans?history=true", headers=student).json()) == 1
    assert client.post(f"/loans/{loan.json()['id']}/return", headers=student).status_code == 409

def test_permissions_and_duplicate_email(client):
    student = register(client)
    assert client.post("/auth/register", json={"email":"s@vit.ac.in", "name":"Again", "password":"password123"}).status_code == 409
    assert client.post("/staff/books", headers=student, json={"isbn":"x", "title":"T", "author":"A", "copies":1}).status_code == 403
    assert client.get("/staff/loans").status_code == 401

def test_staff_can_add_copies_and_view_loans(client):
    student = register(client)
    librarian = staff(client)
    book = make_book(client, librarian)
    added = client.post(f"/staff/books/{book['id']}/copies?count=2", headers=librarian)
    assert added.json()["available_copies"] == 3
    assert client.post(f"/books/{book['id']}/borrow", headers=student).status_code == 201
    assert len(client.get("/staff/loans?active=true", headers=librarian).json()) == 1


def test_staff_can_update_catalogue_and_reject_duplicate_isbn(client):
    librarian = staff(client)
    first = make_book(client, librarian)
    second = client.post("/staff/books", headers=librarian, json={"isbn":"978-2", "title":"Databases", "author":"B. Author", "copies":0}).json()
    changed = client.patch(f"/staff/books/{first['id']}", headers=librarian, json={"title":"Algorithms, Revised", "department":"IT"})
    assert changed.status_code == 200
    assert changed.json()["title"] == "Algorithms, Revised"
    assert changed.json()["department"] == "IT"
    assert changed.json()["total_copies"] == 1
    assert client.patch(f"/staff/books/{first['id']}", headers=librarian, json={"isbn":second["isbn"]}).status_code == 409
    assert client.patch(f"/staff/books/{first['id']}", headers=librarian, json={}).status_code == 422
    assert client.patch(f"/staff/books/9999", headers=librarian, json={"title":"Missing"}).status_code == 404
